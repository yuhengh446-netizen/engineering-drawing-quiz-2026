import argparse
import base64
import json
import mimetypes
import os
import sqlite3
import struct
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from drawing_engine.numbering import sync_question_numbers


ROOT = Path(__file__).resolve().parent
SQLITE_PATH = ROOT / "database.db"
SEED_SQLITE_PATH = ROOT / "database.seed.sqlite3"
TEMPLATE_PATH = ROOT / "template" / "template"
PPT_IMAGE_PATH = ROOT / "template" / "ppt"

CHAPTERS = [
    (1, "制图基础与国家标准"),
    (2, "投影基础与三视图"),
    (3, "点线面与基本体"),
    (4, "截交线与相贯线"),
    (5, "组合体视图与尺寸标注"),
    (6, "零件图表达方法"),
    (7, "装配图识读"),
    (8, "组合体绘图"),
    (9, "经典例题"),
    (10, "组合体试题选择"),
]

ASSEMBLY_CHOICE_QUESTIONS = [
    {"source_key": "assembly-choice:01", "text": "在下列五组视图中，正确的两组视图是：", "options": ["A", "B", "C", "D", "E"], "correct": "CD", "knowledge": "组合体三视图对应关系", "explanation": "根据主、俯、左三视图的投影关系和相互对应关系判断，C、D 两组视图正确。", "image": "choice_01.png", "type": "multiple"},
    {"source_key": "assembly-choice:02", "text": "已知立体的主、俯视图，选择正确的左视图：", "options": ["A", "B"], "correct": "B", "knowledge": "由主俯视图补画左视图", "explanation": "左视图必须同时满足宽相等、高平齐，并与主视图和俯视图的结构对应。", "image": "choice_02.png", "type": "single"},
    {"source_key": "assembly-choice:03", "text": "已知物体的主、俯视图，错误的左视图是：", "options": ["A", "B", "C", "D"], "correct": "A", "knowledge": "三视图投影规律", "explanation": "A 选项中的左视图与已知主视图、俯视图的投影对应关系不一致。", "image": "choice_03.png", "type": "single"},
    {"source_key": "assembly-choice:04", "text": "根据所给的立体图和主、俯视图判断，下面几组左视图绘制正确的是：", "options": ["A", "B", "C", "D"], "correct": "B", "knowledge": "轴测图与三视图转换", "explanation": "B 选项正确表达了立体的高度、宽度及内部轮廓线。", "image": "choice_04.png", "type": "single"},
    {"source_key": "assembly-choice:05", "text": "根据所给的立体图判断，下面几组视图绘制正确的是：", "options": ["A", "B", "C", "D"], "correct": "C", "knowledge": "组合体视图表达", "explanation": "C 选项中的三视图与立体结构相符，投影关系和可见性表达正确。", "image": "choice_05.png", "type": "single"},
    {"source_key": "assembly-choice:06", "text": "根据所给的立体图，判断下面几组视图绘制正确的是：", "options": ["A", "B", "C", "D"], "correct": "D", "knowledge": "组合体三视图", "explanation": "D 选项正确反映了立体的外轮廓、孔和内部不可见轮廓。", "image": "choice_06.png", "type": "single"},
    {"source_key": "assembly-choice:07", "text": "根据所给的立体图判断，下面几组视图绘制正确的是：", "options": ["A", "B", "C", "D"], "correct": "A", "knowledge": "三视图线型与结构", "explanation": "A 选项的三视图与轴测图在形状、位置及虚线表达上相符。", "image": "choice_07.png", "type": "single"},
    {"source_key": "assembly-choice:08", "text": "找出正确的第三视图：", "options": ["A", "B", "C", "D"], "correct": "B", "knowledge": "第三视图补画", "explanation": "B 选项同时满足主视图与俯视图提供的高度、宽度和轮廓条件。", "image": "choice_08.png", "type": "single"},
]

CLASSIC_QUESTIONS = [
    {
        "source_key": "classic:projection:01",
        "text": "一般位置平面的各投影均为类似形，不能由单一投影直接读出它对投影面的倾角。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 1,
        "knowledge": "一般位置平面的投影特性",
        "explanation": "一般位置平面对三个基本投影面都倾斜，三个投影均为缩小的类似形，均不直接反映真实倾角。",
    },
    {
        "source_key": "classic:projection:02",
        "text": "投影面垂直面有一个投影具有积聚性；投影面平行面有两个投影具有积聚性。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 1,
        "knowledge": "特殊位置平面的投影特性",
        "explanation": "平面垂直某一投影面时，在该投影面上的投影积聚成直线；平行某一投影面时，在另外两个投影面上的投影均积聚成直线。",
    },
    {
        "source_key": "classic:projection:03",
        "text": "依次能在投影图上反映平面倾角 α、β、γ 的平面是（ ）。",
        "options": [
            "侧垂面、铅垂面、正垂面",
            "正垂面、侧垂面、铅垂面",
            "铅垂面、正垂面、侧垂面",
            "侧垂面、正垂面、铅垂面",
        ],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "平面对投影面的倾角",
        "explanation": "侧垂面可反映 α、β，铅垂面可反映 β、γ，正垂面可反映 α、γ，因此可依次选侧垂面、铅垂面、正垂面。",
    },
    {
        "source_key": "classic:projection:04",
        "text": "一般位置平面内可以包含一条平行于某一基本投影面的直线。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 1,
        "knowledge": "平面内的投影面平行线",
        "explanation": "一般位置平面内可作水平线、正平线或侧平线，这类直线只平行一个基本投影面。",
    },
    {
        "source_key": "classic:projection:05",
        "text": "一般位置平面内可以包含一条垂直于某一基本投影面的直线。",
        "options": [], "correct": "F", "type": "judge", "difficulty": 2,
        "knowledge": "直线与平面的位置关系",
        "explanation": "若平面内含有某投影面的垂直线，该平面也必垂直于该投影面，因而不再是一般位置平面。",
    },
    {
        "source_key": "classic:projection:06",
        "text": "凡是垂直于 V 面的平面都属于正垂面。",
        "options": [], "correct": "F", "type": "judge", "difficulty": 2,
        "knowledge": "平面的分类",
        "explanation": "水平面和侧平面也都垂直于 V 面；只有同时对另外两个投影面倾斜的平面才称为正垂面。",
    },
    {
        "source_key": "classic:projection:07",
        "text": "过一条一般位置直线，可以作出的铅垂面有（ ）。",
        "options": ["一个", "两个", "无数个", "不能作出"],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "过直线作投影面垂直面",
        "explanation": "铅垂面在 H 面上的投影积聚为直线，该积聚线只能与已知直线的水平投影重合，因此唯一。",
    },
    {
        "source_key": "classic:projection:08",
        "text": "在两投影面体系中，某点的两个投影都位于平面的边框投影内，就能判定该点一定在平面内。",
        "options": [], "correct": "F", "type": "judge", "difficulty": 1,
        "knowledge": "点在平面内的判定",
        "explanation": "边框范围只能说明投影位置；还必须证明该点位于平面内的一条直线上，才能判定点在平面内。",
    },
    {
        "source_key": "classic:projection:09",
        "text": "平面相对 V 面的最大斜度线，必垂直于该平面内的正平线。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 2,
        "knowledge": "平面的最大斜度线",
        "explanation": "对 V 面的最大斜度线与平面内的 V 面平行线（正平线）垂直。",
    },
    {
        "source_key": "classic:projection:10",
        "text": "平面对某投影面的倾角，等于该平面对该投影面的最大斜度线与其投影之间的夹角。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 2,
        "knowledge": "平面倾角的求法",
        "explanation": "最大斜度线与其在相应投影面上的投影所成的角，真实反映平面对该投影面的倾角。",
    },
    {
        "source_key": "classic:projection:11",
        "text": "一条直线平行于一个平面，就必然平行于该平面内的所有直线。",
        "options": [], "correct": "F", "type": "judge", "difficulty": 1,
        "knowledge": "直线与平面平行",
        "explanation": "直线平行于平面，只需与平面内某一条直线平行；它不可能同时平行于平面内方向不同的所有直线。",
    },
    {
        "source_key": "classic:projection:12",
        "text": "一个平面内有两条直线都平行于同一投影面，就能判定该平面平行于该投影面。",
        "options": [], "correct": "F", "type": "judge", "difficulty": 2,
        "knowledge": "平面与投影面平行的判定",
        "explanation": "这两条直线可能互相平行。只有平面内两条相交直线均平行于同一投影面，才能判定两平面平行。",
    },
    {
        "source_key": "classic:projection:13",
        "text": "一条铅垂线与一般位置平面相交时，交点的水平投影与该直线的水平投影重合。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 1,
        "knowledge": "铅垂线的积聚投影",
        "explanation": "铅垂线垂直 H 面，其水平投影积聚为一点，直线上的交点也投影到同一点。",
    },
    {
        "source_key": "classic:projection:14",
        "text": "水平面与正垂面的交线是一条正垂线。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 2,
        "knowledge": "特殊位置平面的交线",
        "explanation": "交线位于水平面内且垂直 V 面，因此属于正垂线。",
    },
    {
        "source_key": "classic:projection:15",
        "text": "铅垂面与侧垂面的交线一定是侧垂线。",
        "options": [], "correct": "F", "type": "judge", "difficulty": 2,
        "knowledge": "两平面的交线",
        "explanation": "交线方向由两个平面的具体位置共同决定，不能只凭平面类别断定为侧垂线。",
    },
    {
        "source_key": "classic:projection:16",
        "text": "两个一般位置平面的交线一定是一般位置直线。",
        "options": [], "correct": "F", "type": "judge", "difficulty": 2,
        "knowledge": "两一般位置平面的交线",
        "explanation": "两个一般位置平面的交线也可能是投影面平行线或投影面垂直线，须由具体位置判断。",
    },
    {
        "source_key": "classic:projection:17",
        "text": "用辅助平面法求一般位置直线与平面的交点，第一步应（ ）。",
        "options": [
            "过已知直线作一个投影面垂直的辅助平面",
            "任取一个与已知直线平行的平面",
            "先求已知直线的实长",
            "先将已知平面变换成投影面平行面",
        ],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "辅助平面法",
        "explanation": "先过已知直线作投影面垂直的辅助平面，再求辅助平面与已知平面的交线，最后求该交线与已知直线的交点。",
    },
    {
        "source_key": "classic:projection:18",
        "text": "一直线与一平面斜交。过交点且与已知直线垂直的平面内直线有（ ）。",
        "options": ["一条", "两条", "无数条", "不存在"],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "直线与平面垂直",
        "explanation": "若直线与平面斜交，则平面内过交点与该直线垂直的方向唯一，因此只能作一条。",
    },
    {
        "source_key": "classic:projection:19",
        "text": "一直线与一平面斜交。过该直线且与已知平面垂直的平面有（ ）。",
        "options": ["一个", "两个", "无数个", "不存在"],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "两平面垂直",
        "explanation": "该平面由已知直线和过交点的已知平面法线唯一确定。",
    },
    {
        "source_key": "classic:change-plane:01",
        "text": "在 H/V 体系中变换投影面时，新投影到新投影轴的距离等于（ ）。",
        "options": [
            "被变换投影到原投影轴的距离",
            "不变投影到原投影轴的距离",
            "两旧投影之间的距离",
            "空间点到新投影面的距离",
        ],
        "correct": "A", "type": "single", "difficulty": 1,
        "knowledge": "换面法的投影规律",
        "explanation": "换面时点到未变投影面的距离不变，因此新投影到新轴的距离等于被替换投影到原轴的距离。",
    },
    {
        "source_key": "classic:change-plane:02",
        "text": "连续使用换面法时，应交替变换 H 投影面和 V 投影面。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 1,
        "knowledge": "换面法的基本规则",
        "explanation": "每次保留一个投影面并替换另一个投影面；连续换面时需交替替换 H、V 面。",
    },
    {
        "source_key": "classic:change-plane:03",
        "text": "一般位置直线经一次换面可变成投影面平行线，再换面一次可变成投影面垂直线。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 2,
        "knowledge": "直线的换面",
        "explanation": "第一次换面使新投影面平行于直线以求实长，第二次换面使新投影面垂直于直线，使其投影积聚成点。",
    },
    {
        "source_key": "classic:change-plane:04",
        "text": "将一般位置平面变换为投影面平行面，正确的两次换面顺序是（ ）。",
        "options": [
            "先变成投影面垂直面，再变成投影面平行面",
            "先变成投影面平行面，再变成投影面垂直面",
            "连续两次都变成投影面垂直面",
            "一次换面即可直接完成",
        ],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "平面的换面",
        "explanation": "先令新投影面垂直于平面，使平面投影积聚成直线；再令另一新投影面平行于平面，得到实形。",
    },
    {
        "source_key": "classic:change-plane:05",
        "text": "用换面法求两条平行一般位置直线之间的真实距离，应使它们最终变换为（ ）。",
        "options": ["投影面垂直线", "投影面平行线", "一般位置直线", "相交直线"],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "两平行线间的距离",
        "explanation": "两直线最终垂直于新投影面时均积聚成点，两点间距离即为两平行直线的真实距离。",
    },
    {
        "source_key": "classic:change-plane:06",
        "text": "用换面法求两平面的夹角，可将两平面的交线变换成投影面垂直线。",
        "options": [], "correct": "T", "type": "judge", "difficulty": 2,
        "knowledge": "两平面夹角",
        "explanation": "交线积聚成点后，两平面在该投影面上都积聚成直线，两直线的夹角即为两平面的真实夹角。",
    },
    {
        "source_key": "classic:line-example:ab",
        "text": "观察题图，直线 AB 属于哪一类特殊位置直线？",
        "options": ["正平线", "水平线", "侧平线", "正垂线"],
        "correct": "A", "type": "single", "difficulty": 1,
        "knowledge": "正平线的投影特性",
        "explanation": "AB 平行于 V 面，因此是正平线；其正面投影反映实长。", "image": "line",
    },
    {
        "source_key": "classic:line-example:cd",
        "text": "观察题图，直线 CD 属于哪一类特殊位置直线？",
        "options": ["水平线", "侧平线", "正平线", "铅垂线"],
        "correct": "B", "type": "single", "difficulty": 1,
        "knowledge": "侧平线的投影特性",
        "explanation": "CD 平行于 W 面，因此是侧平线；其侧面投影反映实长。", "image": "line",
    },
    {
        "source_key": "classic:line-example:mn",
        "text": "观察题图，直线 MN 属于哪一类特殊位置直线？",
        "options": ["水平线", "正平线", "侧垂线", "铅垂线"],
        "correct": "A", "type": "single", "difficulty": 1,
        "knowledge": "水平线的投影特性",
        "explanation": "MN 平行于 H 面，因此是水平线；其水平投影反映实长。", "image": "line",
    },
    {
        "source_key": "classic:line-example:ce",
        "text": "观察题图，直线 CE 属于哪一类投影面垂直线？",
        "options": ["正垂线", "铅垂线", "侧垂线", "一般位置直线"],
        "correct": "B", "type": "single", "difficulty": 1,
        "knowledge": "铅垂线的投影特性",
        "explanation": "CE 垂直于 H 面，因此是铅垂线，其水平投影积聚成一点。", "image": "line",
    },
    {
        "source_key": "classic:line-example:bc",
        "text": "观察题图，直线 BC 属于哪一类投影面垂直线？",
        "options": ["正垂线", "铅垂线", "侧垂线", "水平线"],
        "correct": "A", "type": "single", "difficulty": 1,
        "knowledge": "正垂线的投影特性",
        "explanation": "BC 垂直于 V 面，因此是正垂线，其正面投影积聚成一点。", "image": "line",
    },
    {
        "source_key": "classic:line-example:cf",
        "text": "观察题图，直线 CF 属于哪一类投影面垂直线？",
        "options": ["铅垂线", "正垂线", "侧垂线", "正平线"],
        "correct": "C", "type": "single", "difficulty": 1,
        "knowledge": "侧垂线的投影特性",
        "explanation": "CF 垂直于 W 面，因此是侧垂线，其侧面投影积聚成一点。", "image": "line",
    },
    {
        "source_key": "classic:plane-example:m",
        "text": "观察题图，平面 M 属于哪一类特殊位置平面？",
        "options": ["水平面", "正平面", "侧平面", "铅垂面"],
        "correct": "A", "type": "single", "difficulty": 1,
        "knowledge": "水平面的投影特性",
        "explanation": "M 平行于 H 面，是水平面；其水平投影反映实形。", "image": "plane",
    },
    {
        "source_key": "classic:plane-example:p",
        "text": "观察题图，平面 P 属于哪一类投影面垂直面？",
        "options": ["正垂面", "铅垂面", "侧垂面", "一般位置平面"],
        "correct": "B", "type": "single", "difficulty": 1,
        "knowledge": "铅垂面的投影特性",
        "explanation": "P 垂直于 H 面，是铅垂面；其水平投影积聚成直线。", "image": "plane",
    },
    {
        "source_key": "classic:plane-example:n",
        "text": "观察题图，平面 N 属于哪一类投影面平行面？",
        "options": ["水平面", "正平面", "侧平面", "正垂面"],
        "correct": "B", "type": "single", "difficulty": 1,
        "knowledge": "正平面的投影特性",
        "explanation": "N 平行于 V 面，是正平面；其正面投影反映实形。", "image": "plane",
    },
    {
        "source_key": "classic:plane-example:q",
        "text": "观察题图，平面 Q 属于哪一类投影面垂直面？",
        "options": ["铅垂面", "正垂面", "侧垂面", "一般位置平面"],
        "correct": "B", "type": "single", "difficulty": 1,
        "knowledge": "正垂面的投影特性",
        "explanation": "Q 垂直于 V 面，是正垂面；其正面投影积聚成直线。", "image": "plane",
    },
    {
        "source_key": "classic:plane-example:k",
        "text": "观察题图，平面 K 属于哪一类投影面平行面？",
        "options": ["水平面", "正平面", "侧平面", "侧垂面"],
        "correct": "C", "type": "single", "difficulty": 1,
        "knowledge": "侧平面的投影特性",
        "explanation": "K 平行于 W 面，是侧平面；其侧面投影反映实形。", "image": "plane",
    },
    {
        "source_key": "classic:plane-example:r",
        "text": "观察题图，平面 R 属于哪一类投影面垂直面？",
        "options": ["正垂面", "铅垂面", "侧垂面", "一般位置平面"],
        "correct": "C", "type": "single", "difficulty": 1,
        "knowledge": "侧垂面的投影特性",
        "explanation": "R 垂直于 W 面，是侧垂面；其侧面投影积聚成直线。", "image": "plane",
    },
    {
        "source_key": "classic:color-example:red",
        "text": "观察三视图及轴测图，图中红色标出的棱线属于（ ）。",
        "options": ["正平线", "水平线", "侧平线", "正垂线"],
        "correct": "A", "type": "single", "difficulty": 2,
        "knowledge": "由三视图判断正平线",
        "explanation": "红线的水平投影平行于投影轴，正面投影反映实长，因此红线是正平线。", "image": "color",
    },
    {
        "source_key": "classic:color-example:blue",
        "text": "观察三视图及轴测图，图中蓝色标出的棱线属于（ ）。",
        "options": ["铅垂线", "正垂线", "侧垂线", "水平线"],
        "correct": "C", "type": "single", "difficulty": 2,
        "knowledge": "由三视图判断侧垂线",
        "explanation": "蓝线在侧面投影中积聚为一点，因此它垂直于 W 面，是侧垂线。", "image": "color",
    },
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    sort_order INTEGER NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'admin')),
    score INTEGER NOT NULL DEFAULT 0 CHECK (score >= 0)
);

CREATE TABLE IF NOT EXISTS question_images (
    id BIGSERIAL PRIMARY KEY,
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    image_data BYTEA NOT NULL,
    source_path TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS questions (
    id BIGSERIAL PRIMARY KEY,
    chapter_id INTEGER NOT NULL REFERENCES chapters(id),
    text TEXT NOT NULL,
    options JSONB NOT NULL DEFAULT '[]'::jsonb,
    correct_answer TEXT,
    difficulty INTEGER NOT NULL DEFAULT 1,
    image_id BIGINT REFERENCES question_images(id),
    question_type TEXT NOT NULL DEFAULT 'single'
        CHECK (question_type IN ('single', 'multiple', 'judge', 'fill', 'drawing')),
    knowledge_point TEXT,
    explanation TEXT,
    display_order INTEGER NOT NULL DEFAULT 0,
    source_key TEXT UNIQUE,
    retired BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS answers (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question_id BIGINT NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    answer_text TEXT,
    drawing_data BYTEA,
    drawing_mime TEXT,
    drawing_result_data BYTEA,
    drawing_result_mime TEXT,
    drawing_score INTEGER,
    drawing_status TEXT,
    drawing_error TEXT,
    drawing_elapsed_ms INTEGER,
    drawing_algorithm_version TEXT,
    drawing_original_filename TEXT,
    is_correct BOOLEAN NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_chapter_progress (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
    is_unlocked BOOLEAN NOT NULL DEFAULT FALSE,
    is_completed BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE(user_id, chapter_id)
);

CREATE INDEX IF NOT EXISTS idx_questions_chapter ON questions(chapter_id, display_order, id);
CREATE INDEX IF NOT EXISTS idx_answers_user_question ON answers(user_id, question_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_progress_user ON user_chapter_progress(user_id, chapter_id);
"""


def natural_key(path):
    return tuple(int(part) for part in path.stem.split("-"))


def create_database(admin_url, database, app_user, app_password, recreate=False):
    with psycopg.connect(admin_url, autocommit=True) as conn:
        role_exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (app_user,)).fetchone()
        if role_exists:
            conn.execute(
                sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                    sql.Identifier(app_user), sql.Literal(app_password)
                )
            )
        else:
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(app_user), sql.Literal(app_password)
                )
            )

        database_exists = conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database,)).fetchone()
        if database_exists and recreate:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()",
                (database,),
            )
            conn.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))
            database_exists = None
        if not database_exists:
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(database), sql.Identifier(app_user)
                )
            )
        else:
            conn.execute(
                sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    sql.Identifier(database), sql.Identifier(app_user)
                )
            )


def insert_image(conn, path, source_path):
    mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return insert_image_data(conn, path.name, mime_type, path.read_bytes(), source_path)


def insert_image_data(conn, filename, mime_type, image_data, source_path):
    return conn.execute(
        """
        INSERT INTO question_images(filename, mime_type, image_data, source_path)
        VALUES(%s, %s, %s, %s)
        ON CONFLICT(source_path) DO UPDATE SET
            filename=EXCLUDED.filename,
            mime_type=EXCLUDED.mime_type,
            image_data=EXCLUDED.image_data
        RETURNING id
        """,
        (filename, mime_type, image_data, source_path),
    ).fetchone()[0]


def png_dimensions(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("经典例题图片必须为 PNG 格式")
    return struct.unpack(">II", data[16:24])


def cropped_svg(path, crop, masks=()):
    data = path.read_bytes()
    image_width, image_height = png_dimensions(data)
    crop_x, crop_y, crop_width, crop_height = crop
    encoded = base64.b64encode(data).decode("ascii")
    mask_markup = "".join(
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="#fff"/>'
        for x, y, width, height in masks
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{crop_width}" height="{crop_height}" '
        f'viewBox="{crop_x} {crop_y} {crop_width} {crop_height}">'
        f'<image x="0" y="0" width="{image_width}" height="{image_height}" '
        f'href="data:image/png;base64,{encoded}"/>{mask_markup}</svg>'
    ).encode("utf-8")


def insert_classic_images(conn):
    specs = {
        "line": {
            "filename": "classic-line-example.svg",
            "source": "5a3e57c477414cca090f7ac392b46b9.png",
            "crop": (90, 110, 670, 580),
            "masks": (),
        },
        "plane": {
            "filename": "classic-plane-example.svg",
            "source": "392bdd05a6928436223841eb0ffa10d.png",
            "crop": (30, 70, 1400, 670),
            "masks": (),
        },
        "color": {
            "filename": "classic-color-example.svg",
            "source": "8e110248f1f0e1369e8df5c89c7e5fb.png",
            "crop": (60, 170, 1275, 875),
            "masks": ((975, 220, 285, 245),),
        },
    }
    result = {}
    for key, spec in specs.items():
        path = PPT_IMAGE_PATH / spec["source"]
        if not path.is_file():
            raise FileNotFoundError(f"缺少经典例题图片：{path}")
        source_path = f"classic-crop:{spec['source']}:{key}"
        result[key] = insert_image_data(
            conn,
            spec["filename"],
            "image/svg+xml",
            cropped_svg(path, spec["crop"], spec["masks"]),
            source_path,
        )
    return result


def validate_classic_questions():
    source_keys = set()
    image_keys = {"line", "plane", "color"}
    for question in CLASSIC_QUESTIONS:
        source_key = question["source_key"]
        if source_key in source_keys:
            raise ValueError(f"经典例题来源编号重复：{source_key}")
        source_keys.add(source_key)
        question_type = question["type"]
        correct = question["correct"]
        options = question["options"]
        if question_type == "single" and (len(options) != 4 or correct not in "ABCD"):
            raise ValueError(f"单选题答案或选项无效：{source_key}")
        if question_type == "judge" and (options or correct not in ("T", "F")):
            raise ValueError(f"判断题答案或选项无效：{source_key}")
        if question.get("image") not in image_keys | {None}:
            raise ValueError(f"经典例题图片键无效：{source_key}")


def import_classic_questions(conn):
    validate_classic_questions()
    conn.execute(
        """
        INSERT INTO chapters(id, title, sort_order) VALUES(9, '经典例题', 9)
        ON CONFLICT(id) DO UPDATE SET title=EXCLUDED.title, sort_order=EXCLUDED.sort_order
        """
    )
    images = insert_classic_images(conn)
    for display_order, question in enumerate(CLASSIC_QUESTIONS, 1):
        image_id = images.get(question.get("image"))
        conn.execute(
            """
            INSERT INTO questions(
                chapter_id, text, options, correct_answer, difficulty, image_id,
                question_type, knowledge_point, explanation, display_order, source_key
            ) VALUES(9, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(source_key) DO UPDATE SET
                chapter_id=EXCLUDED.chapter_id, text=EXCLUDED.text, options=EXCLUDED.options,
                correct_answer=EXCLUDED.correct_answer, difficulty=EXCLUDED.difficulty,
                image_id=EXCLUDED.image_id, question_type=EXCLUDED.question_type,
                knowledge_point=EXCLUDED.knowledge_point, explanation=EXCLUDED.explanation,
                display_order=EXCLUDED.display_order
            """,
            (
                question["text"],
                json.dumps(question["options"], ensure_ascii=False),
                question["correct"],
                question["difficulty"],
                image_id,
                question["type"],
                question["knowledge"],
                question["explanation"],
                display_order,
                question["source_key"],
            ),
        )
    return len(CLASSIC_QUESTIONS)


def import_assembly_choice_questions(conn):
    conn.execute(
        """
        INSERT INTO chapters(id, title, sort_order) VALUES(10, '组合体试题选择', 10)
        ON CONFLICT(id) DO UPDATE SET title=EXCLUDED.title, sort_order=EXCLUDED.sort_order
        """
    )
    for display_order, question in enumerate(ASSEMBLY_CHOICE_QUESTIONS, 1):
        path = ROOT / 'assets' / 'questions' / '组合体选择' / question['image']
        if not path.is_file():
            raise FileNotFoundError(f"缺少组合体选择题图片：{path}")
        image_id = insert_image(conn, path, path.relative_to(ROOT).as_posix())
        conn.execute(
            """
            INSERT INTO questions(
                chapter_id, text, options, correct_answer, difficulty, image_id,
                question_type, knowledge_point, explanation, display_order, source_key
            ) VALUES(10, %s, %s::jsonb, %s, 2, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(source_key) DO UPDATE SET
                chapter_id=EXCLUDED.chapter_id, text=EXCLUDED.text, options=EXCLUDED.options,
                correct_answer=EXCLUDED.correct_answer, image_id=EXCLUDED.image_id,
                question_type=EXCLUDED.question_type, knowledge_point=EXCLUDED.knowledge_point,
                explanation=EXCLUDED.explanation, display_order=EXCLUDED.display_order
            """,
            (
                question['text'], json.dumps(question['options'], ensure_ascii=False), question['correct'],
                image_id, question['type'], question['knowledge'], question['explanation'],
                display_order, question['source_key'],
            ),
        )
    return len(ASSEMBLY_CHOICE_QUESTIONS)


def import_legacy_data(conn):
    sqlite_path = SQLITE_PATH if SQLITE_PATH.is_file() else SEED_SQLITE_PATH
    sqlite_conn = sqlite3.connect(sqlite_path.as_uri() + "?mode=ro", uri=True)
    sqlite_conn.row_factory = sqlite3.Row

    for chapter_id, title in CHAPTERS:
        conn.execute(
            """
            INSERT INTO chapters(id, title, sort_order) VALUES(%s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET title=EXCLUDED.title, sort_order=EXCLUDED.sort_order
            """,
            (chapter_id, title, chapter_id),
        )

    for row in sqlite_conn.execute("SELECT * FROM users ORDER BY id"):
        conn.execute(
            """
            INSERT INTO users(id, username, password, role, score) VALUES(%s, %s, %s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET
                username=EXCLUDED.username, password=EXCLUDED.password,
                role=EXCLUDED.role, score=EXCLUDED.score
            """,
            (row["id"], row["username"], row["password"], row["role"], row["score"] or 0),
        )

    for row in sqlite_conn.execute("SELECT * FROM questions ORDER BY id"):
        image_id = None
        image_path = row["image_path"]
        if image_path:
            path = ROOT / Path(image_path)
            if path.is_file():
                image_id = insert_image(conn, path, Path(image_path).as_posix())
        options = [row["optionA"], row["optionB"], row["optionC"], row["optionD"]]
        conn.execute(
            """
            INSERT INTO questions(
                id, chapter_id, text, options, correct_answer, difficulty, image_id,
                question_type, knowledge_point, explanation, display_order, source_key
            ) VALUES(%s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET
                chapter_id=EXCLUDED.chapter_id, text=EXCLUDED.text, options=EXCLUDED.options,
                correct_answer=EXCLUDED.correct_answer, difficulty=EXCLUDED.difficulty,
                image_id=EXCLUDED.image_id, question_type=EXCLUDED.question_type,
                knowledge_point=EXCLUDED.knowledge_point, explanation=EXCLUDED.explanation,
                display_order=EXCLUDED.display_order, source_key=EXCLUDED.source_key
            """,
            (
                row["id"], row["chapter"], row["text"], json.dumps(options, ensure_ascii=False),
                row["correct"], row["difficulty"] or 1, image_id,
                row["question_type"] or "single", row["knowledge_point"], row["explanation"],
                row["id"], f"legacy:{row['id']}",
            ),
        )

    for row in sqlite_conn.execute("SELECT * FROM answers ORDER BY id"):
        conn.execute(
            """
            INSERT INTO answers(id, user_id, question_id, answer_text, is_correct)
            VALUES(%s, %s, %s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET
                user_id=EXCLUDED.user_id, question_id=EXCLUDED.question_id,
                answer_text=EXCLUDED.answer_text, is_correct=EXCLUDED.is_correct
            """,
            (row["id"], row["user_id"], row["question_id"], row["answer"], bool(row["is_correct"])),
        )

    for row in sqlite_conn.execute("SELECT * FROM user_chapter_progress ORDER BY id"):
        conn.execute(
            """
            INSERT INTO user_chapter_progress(id, user_id, chapter_id, is_unlocked, is_completed)
            VALUES(%s, %s, %s, %s, %s)
            ON CONFLICT(user_id, chapter_id) DO UPDATE SET
                is_unlocked=EXCLUDED.is_unlocked, is_completed=EXCLUDED.is_completed
            """,
            (row["id"], row["user_id"], row["chapter"], bool(row["is_unlocked"]), bool(row["is_completed"])),
        )
    sqlite_conn.close()


def import_drawing_questions(conn):
    from drawing_engine.engine import mapping_for

    candidates = []
    for group in range(1, 11):
        topic = f"6-{group}"
        for sub in range(1, 5 if group == 6 else 3):
            path = TEMPLATE_PATH / "6题面" / topic / f"{topic}-{sub}.png"
            source_path = path.relative_to(ROOT).as_posix()
            mapping = mapping_for({"source_key": source_path})
            if not path.is_file() or not mapping or not Path(mapping["template_path"]).is_file():
                raise RuntimeError(f"绘图题 {topic}-{sub} 缺少题面、批改配置或答案模板")
            if group <= 3:
                prompt = "补画组合体三视图中的漏线。"
            elif group == 4:
                prompt = "完成组合体的另一视图。"
            elif group == 5:
                prompt = "根据已知主视图，补画俯视图、左视图中的漏线。"
            else:
                prompt = "根据两视图补画另一视图。"
            candidates.append((path, source_path, f"习题 {topic}-{sub}：{prompt}"))

    for order, (path, source_path, text) in enumerate(candidates, 1):
        image_id = insert_image(conn, path, source_path)
        conn.execute(
            """
            INSERT INTO questions(
                chapter_id, text, options, correct_answer, difficulty, image_id,
                question_type, knowledge_point, explanation, display_order, source_key
            ) VALUES(8, %s, '[]'::jsonb, NULL, 2, %s, 'drawing', %s, %s, %s, %s)
            ON CONFLICT(source_key) DO UPDATE SET
                text=EXCLUDED.text, image_id=EXCLUDED.image_id, display_order=EXCLUDED.display_order,
                knowledge_point=EXCLUDED.knowledge_point, explanation=EXCLUDED.explanation, retired=FALSE
            """,
            (
                text,
                image_id,
                "组合体绘图",
                "请上传对应题号的作业扫描图，注意视图对应关系、线型和结构表达。",
                order,
                source_path,
            ),
        )
    return len(candidates)


def replace_drawing_questions(conn):
    """Replace chapter 8 while keeping questions referenced by historical records."""
    conn.execute("ALTER TABLE questions ADD COLUMN IF NOT EXISTS retired BOOLEAN NOT NULL DEFAULT FALSE")
    conn.execute("LOCK TABLE questions IN SHARE ROW EXCLUSIVE MODE")
    count = import_drawing_questions(conn)
    conn.execute("""
        UPDATE questions SET retired=TRUE
        WHERE chapter_id=8 AND question_type='drawing' AND NOT retired
          AND COALESCE(source_key, '') NOT LIKE 'template/template/6题面/%'
    """)
    removed = conn.execute("""
        DELETE FROM questions q
        WHERE q.chapter_id=8 AND q.question_type='drawing' AND q.retired
          AND NOT EXISTS (SELECT 1 FROM answers a WHERE a.question_id=q.id)
          AND NOT EXISTS (SELECT 1 FROM assignment_questions a WHERE a.question_id=q.id)
          AND NOT EXISTS (SELECT 1 FROM question_threads t WHERE t.question_id=q.id)
          AND NOT EXISTS (SELECT 1 FROM chapter_challenge_progress p WHERE p.question_id=q.id)
        RETURNING image_id
    """).fetchall()
    image_ids = [image_id for (image_id,) in removed if image_id is not None]
    if image_ids:
        conn.execute("""
            DELETE FROM question_images i WHERE i.id=ANY(%s)
              AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.image_id=i.id)
        """, (image_ids,))
    sync_question_numbers(conn)
    active = conn.execute("SELECT COUNT(*) FROM questions WHERE chapter_id=8 AND NOT retired").fetchone()[0]
    if active != count:
        raise RuntimeError(f"组合体绘图题量校验失败：预期 {count}，实际 {active}")
    conn.execute("UPDATE user_chapter_progress SET is_completed=FALSE WHERE chapter_id=8")
    return count, len(removed)


def ensure_accounts_and_progress(conn):
    if admin_password := os.getenv("APP_ADMIN_PASSWORD"):
        conn.execute(
            """
            INSERT INTO users(username, password, role, score) VALUES('admin', %s, 'admin', 0)
            ON CONFLICT(username) DO NOTHING
            """, (admin_password,)
        )
    users = conn.execute("SELECT id FROM users ORDER BY id").fetchall()
    for (user_id,) in users:
        for chapter_id, _ in CHAPTERS:
            conn.execute(
                """
                INSERT INTO user_chapter_progress(user_id, chapter_id, is_unlocked, is_completed)
                VALUES(%s, %s, %s, FALSE)
                ON CONFLICT(user_id, chapter_id) DO NOTHING
                """,
                (user_id, chapter_id, chapter_id == 1),
            )


def reset_sequences(conn):
    for table in ("users", "question_images", "questions", "answers", "user_chapter_progress"):
        conn.execute(
            sql.SQL(
                "SELECT setval(pg_get_serial_sequence(%s, 'id'), COALESCE((SELECT MAX(id) FROM {}), 1), TRUE)"
            ).format(sql.Identifier(table)),
            (table,),
        )


def verify(conn, drawing_count, classic_count, assembly_choice_count):
    counts = {}
    for table in ("users", "chapters", "questions", "question_images", "answers", "user_chapter_progress"):
        counts[table] = conn.execute(
            sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table))
        ).fetchone()[0]
    actual_drawings = conn.execute(
        "SELECT COUNT(*) FROM questions WHERE chapter_id=8 AND question_type='drawing' AND NOT retired"
    ).fetchone()[0]
    whole_pages = conn.execute(
        "SELECT COUNT(*) FROM questions WHERE chapter_id=8 AND NOT retired AND source_key ~ '/[0-9]+-[0-9]+\\.jpg$'"
    ).fetchone()[0]
    if actual_drawings != drawing_count or whole_pages != 0:
        raise RuntimeError(
            f"绘图题校验失败：期望 {drawing_count}，实际 {actual_drawings}，误导入整页图 {whole_pages}"
        )
    actual_classics = conn.execute(
        "SELECT COUNT(*) FROM questions WHERE chapter_id=9 AND source_key LIKE 'classic:%'"
    ).fetchone()[0]
    if actual_classics != classic_count:
        raise RuntimeError(f"经典例题校验失败：期望 {classic_count}，实际 {actual_classics}")
    actual_assembly_choices = conn.execute(
        "SELECT COUNT(*) FROM questions WHERE chapter_id=10 AND source_key LIKE 'assembly-choice:%'"
    ).fetchone()[0]
    if actual_assembly_choices != assembly_choice_count:
        raise RuntimeError(f"组合体选择题校验失败：期望 {assembly_choice_count}，实际 {actual_assembly_choices}")
    return counts


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="创建 PostgreSQL 题库并迁移现有 SQLite 数据。")
    parser.add_argument("--admin-url", default=os.getenv("POSTGRES_ADMIN_URL"))
    parser.add_argument("--database", default="mechanical_drawing_quiz")
    parser.add_argument("--app-user", default="mechanical_quiz_app")
    parser.add_argument("--app-password", default=os.getenv("POSTGRES_APP_PASSWORD"))
    parser.add_argument("--recreate", action="store_true")
    args = parser.parse_args()

    if not args.admin_url or not args.app_password:
        parser.error("请通过 POSTGRES_ADMIN_URL 和 POSTGRES_APP_PASSWORD 提供数据库连接参数。")

    create_database(args.admin_url, args.database, args.app_user, args.app_password, args.recreate)
    admin_connection = conninfo_to_dict(args.admin_url)
    address = {key: admin_connection[key] for key in ("host", "hostaddr", "port", "sslmode") if key in admin_connection}
    app_url = make_conninfo(dbname=args.database, user=args.app_user, password=args.app_password, **address)
    with psycopg.connect(app_url) as conn:
        conn.execute(SCHEMA_SQL)
        conn.execute("ALTER TABLE questions ADD COLUMN IF NOT EXISTS retired BOOLEAN NOT NULL DEFAULT FALSE")
        import_legacy_data(conn)
        reset_sequences(conn)
        drawing_count = import_drawing_questions(conn)
        conn.execute("""
            UPDATE questions SET retired=TRUE WHERE chapter_id=8 AND question_type='drawing'
              AND COALESCE(source_key, '') NOT LIKE 'template/template/6题面/%'
        """)
        sync_question_numbers(conn)
        classic_count = import_classic_questions(conn)
        assembly_choice_count = import_assembly_choice_questions(conn)
        ensure_accounts_and_progress(conn)
        reset_sequences(conn)
        counts = verify(conn, drawing_count, classic_count, assembly_choice_count)
    print(f"数据库迁移完成：{args.database}")
    print(f"仅导入子图：{drawing_count} 张；整页图：0 张")
    print(f"经典例题：{classic_count} 道")
    print(f"组合体试题选择：{assembly_choice_count} 道")
    for table, count in counts.items():
        print(f"{table}: {count}")


if __name__ == "__main__":
    main()
