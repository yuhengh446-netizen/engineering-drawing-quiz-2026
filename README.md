# 工程图学 · 图纸闯关大冒险

项目使用 Flask + PostgreSQL。题目、题目图片、用户、答题记录和绘图作品均保存在 PostgreSQL 中，应用代码不包含题库数据。

## 当前数据

- 数据库：`mechanical_drawing_quiz`
- 章节：10 个（新增“经典例题”和“组合体试题选择”）
- 旧题：51 道
- 组合体绘图：22 道（习题 6 的 10 个题组，题面来自 `template/template/6题目` 的 PDF）
- 经典例题：39 道（根据 `template/ppt` 中的投影、换面法、直线和平面例题整理）
- 组合体试题选择：8 道（来自“组合体试题选择.docx”，独立章节）

## 启动

首次克隆后，先复制 `.env.example` 为 `.env`，填写本机 PostgreSQL 连接和随机 `SECRET_KEY`，再按下文初始化题库。已有数据库可直接用原配置启动。

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python app.py
```

浏览器访问 `http://127.0.0.1:5000`。

## 初始化题库（首次部署）

`app.py` 启动时只会补建业务字段，`users`、`chapters`、`questions`、`answers` 等基础表必须由 `migrate_to_postgres.py` 建立。**跳过这一步直接启动会报错**，因为应用在导入阶段就会读取并改写这些表。

该脚本会创建数据库、应用角色和全部表，并从 `database.seed.sqlite3` 与 `template/` 导入题库。前置条件是本机已安装 PostgreSQL 并有一个可建库的管理员账号（本例在 PostgreSQL 19 上验证通过）。

```bash
python migrate_to_postgres.py \
  --admin-url "postgresql://postgres:管理员密码@127.0.0.1:5432/postgres" \
  --app-password "为应用角色设置的密码"
```

可选参数：`--database`（默认 `mechanical_drawing_quiz`）、`--app-user`（默认 `mechanical_quiz_app`）、`--recreate`（删库重建）。脚本结束会打印导入结果，正常应为 **10 个章节、120 道题、43 张题图**。

随后把 `.env` 的 `DATABASE_URL` 指向刚建好的库，再启动应用：

```ini
DATABASE_URL=postgresql://mechanical_quiz_app:为应用角色设置的密码@127.0.0.1:5432/mechanical_drawing_quiz
SECRET_KEY=随机 64 位十六进制
```

`/api/register` 只允许注册 `student` 与 `teacher` 两种角色。管理员账号需在数据库中直接把 `users.role` 改为 `admin`。

## 平台限制

绘图题自动批改依赖 `drawing_engine/bin/Review_System.exe`，目前只有 Windows x86-64 版本，**macOS 与 Linux 无法运行绘图判分**（仓库中那 79 MB 的 `libopencv_world490.dll` 即为此模块依赖）。闯关、章节测验、作业、题库维护、空间思维测评等其余模块跨平台可用。

`学生作业/` 存放绘图题示例与批改留档，已在 `.gitignore` 中排除，克隆后为空属正常。

## 教学模块

- **主线闯关与同类补练**：所有学生共享相同题目及顺序。主线答对后自动前进；答错后暂停主线，弹出带知识点提示的同类题。补练再次答错会切换变式，直到答对才解锁下一题。可以稍后补练，但刷新、退出再登录和提交其他作业均不能跳过补练。当前章节游标、已通过题目及补练状态由后端维护。教师与管理员保留题库浏览和绘图测试操作。
- **补练题维护**：`challenge_bank.py` 按已有题目的来源和知识点维护独立变式，不向共用主线插入新题。对独有知识点，利用题目已有解析组织知识理解题；自定义新题应填写准确的知识点和解析。补练不重复增加积分，不把原来的错答改写为正确。主线章节完成以主线答对或补练通过为准。

- **章节知识卡**：进入章节后先展示学习重点、规范提醒、典型思路和学习建议，支持折叠；点击“开始作答”后收起知识卡和视频，只显示题目区。10 章内容集中在 `chapter-knowledge.js`；各章 `resources` 可填写课件标题和链接，目前课件位置留空。
- **章节测验**：点击章节标题旁的“章节测验”，选择题数和时长后随机抽取本章客观题。支持单选、多选、判断、填空，逐题等权评分；绘图题继续使用原有上传批改流程。每个账号同时只能有一份进行中的测验，答案自动暂存到 PostgreSQL，刷新后点击“继续测验”恢复。时间由服务器校验，关闭页面也继续计时；超时后按截止前保存的答案结算，断网期间未成功保存的答案不能在超时后补入。交卷后展示得分、答案解析和最近 30 次测验记录。试卷保存出题时的题目与答案快照，不受后续题库编辑影响；测验不改动练习积分、错题集和章节解锁。
- **题库维护**：管理员在“题库管理”中新增或编辑客观题，设置题干、2–5 个选项、答案、基础/进阶/挑战难度、知识点、解析和 PNG/JPG 题图。支持下载 JSON 模板及每批最多 100 题导入；全部内容校验成功后才统一保存。已有题目不变更 ID、题型和章节，编辑冲突会提示刷新；绘图题保留原题号、题图和算法绑定。题库维护入口仅管理员可用。
- **作业反馈与订正**：作业详情展示各题当前得分和状态，点击“查看反馈”可查看最近一次答案、批改图和老师评语；题目作答页支持“订正并再次提交”。作业状态区分“待审核”和“待订正”。

新增业务表在应用启动时自动创建，重启 `python app.py` 后生效，无需重新迁移或重建题库。首次添加闯关状态表时迁入历史章节练习的正确记录，保留既有作答。接口检查可运行 `python -m unittest test_chapter_challenge test_chapter_quiz test_question_editor test_learning`；测试使用独立 PostgreSQL schema，结束后清理测试数据。

## 界面主题与字体

`style.css` 保留组件布局，最后加载的 `theme.css` 统一控制当前暖色主题和字体。调整颜色时同步检查默认、悬停、聚焦和动画状态。登录后的界面铺满浏览器，不设置应用外框。

中文游戏字体采用站酷快乐体（ZCOOL KuaiLe），字体文件保存在 `assets/fonts/ZCOOLKuaiLe-Regular.ttf`，从本地服务器加载，不依赖用户电脑是否安装幼圆或其他圆体。字体来源为 [Google Fonts](https://github.com/google/fonts/tree/main/ofl/zcoolkuaile)，授权见 `assets/fonts/OFL.txt`。标题、正文和标点使用同一字体族，不合成额外粗体；题目图片保留原始颜色和字形。

管理员和老师的全部章节始终开放，可直接切换章节、跳过未作答题目并浏览下一章；提交答案或刷新页面后也不会重新锁定。学生继续采用完成当前章节后解锁下一章的规则。

进入章节后会先展示知识卡和“教学视频”区域，当前各章视频链接均留空，显示“视频待添加”；点击“开始作答”后隐藏知识卡和视频，显示题目、选项和答题按钮。切换章节时重新展示学习资料。后续在 `chapter-videos.js` 的 `CHAPTER_VIDEO_URLS` 中按章节编号填写完整的 HTTP/HTTPS 链接，即可在新窗口打开视频；空链接和无效链接不会跳转。新增章节未配置时也会自动显示占位。视频区域仅用于章节练习，不出现在作业中，也不影响积分和章节解锁。更新链接后同步修改 `index.html` 中该脚本的版本参数，便于浏览器加载最新配置。

组合体绘图题使用“上传作业图片 → 自动批改 → 查看评分与批改图”的流程，已移除在线画布和画图工具。请上传对应小题的 PNG/JPG 扫描图，保持方向正确并保留完整边框，大小不超过 6MB。原图按原始字节保存，不缩放、不增加留白。失败时可直接重试，不计入错题或积分。

错题集支持上一页、下一页、页码跳转，以及每页 6/12/24 题。订正后刷新会自动调整页码。

管理员可以在同一道绘图题上连续测试：第一次批改后可点击“再次批改当前图片”，也可以更换文件后继续提交。页面下方“本题测试记录”保留该管理员的历次评分、耗时、原图和批改图，支持加载更早记录；刷新或切换回来仍可查看。算法失败和超时也会保存为测试记录，管理员测试不计积分。学生的提交与积分规则保持不变。

绘图题统一使用“习题号-小题号”，例如 `6-1-1`。在第8章可以通过“按题号选题”直接定位；本章进度只表示浏览位置。题目标题、上传区、提交结果、测试历史、批改列表和导出记录使用相同编号。数据库 ID 用于关联作答，不作为绘图题号展示。

每道绘图题保存 `algorithm_topic_id`、`algorithm_sub_id` 两个绑定字段，提交时校验题库来源和前端编号，冲突会拒绝批改；每次作答保存 `drawing_question_code`。全量对应表见 `drawing_engine/题号对应表.csv`，可运行 `python drawing_engine/audit_numbering.py` 重新校验并导出。

管理员上传区提供“查看整页答案模板”。例如 `6-1-1` 的学生题面来自 `template/template/6题面/6-1/6-1-1.png`，算法读取 `template/template/6答案/template/6-1/6-1.jpg` 的蓝线整页答案，按 `6-1` 题组的配置选取第 1 小题。`drawing_engine/chapter6.ini` 定义新题的排版和视图数量，原 `TEST3.16/config.ini` 保留。旧题退出章节题库，已有作业、答疑和作答可继续查询。

现有 22 题对应 10 组模板，其中 `6-6` 包含 4 道小题，其余每组 2 道。上传文件名不决定题号，请按作业上的习题号和小题号选择题目。

算法入口位于 `drawing_engine/engine.py`。每次批改在独立的英文临时目录中复制答案模板、写入合并后的配置，再调用 C++ 程序并校验评分及结果图。评分仍为 65/75/85/95 分，通过线默认 75 分；首次通过获得 6/8/10 积分，重复通过不重复加分。

本机已使用 OpenCV 4.9.0 和 MinGW 重新编译原始 `TEST3.16`，输出及运行库在 `drawing_engine/bin`。原始 main.cpp、library.cpp、library.hpp 和 config.ini 没有修改，SHA256 记录在 `drawing_engine/source-hashes.json`。旧程序依赖 OpenCV 4.11.0，仍原样保留；新旧 OpenCV 版本的结果一致性尚未做对照验证。

重新构建：

```powershell
.\drawing_engine\build.ps1
```

其他机器可通过构建脚本的 `-Compiler` 和 `-OpenCV` 参数指定 MinGW 和 OpenCV 4.9 安装目录。也可通过环境变量 `DRAWING_ENGINE_EXE`、`DRAWING_RUNTIME_PATH`、`DRAWING_TEMPLATE_ROOT`、`DRAWING_JOB_ROOT`、`DRAWING_TIMEOUT_SECONDS` 调整路径和超时；临时目录必须为较短的英文路径。管理员在“题库管理”页可以查看程序的实际启动检查结果。

## 初始化数据库

在 `.env` 中设置 `POSTGRES_ADMIN_URL` 和 `POSTGRES_APP_PASSWORD`，后者应与 `DATABASE_URL` 中的应用账号密码一致。首次初始化如需管理员账号，设置 `APP_ADMIN_PASSWORD`，用户名为 `admin`。

```powershell
python migrate_to_postgres.py
```

仓库附带的 `database.seed.sqlite3` 只含基础题目。迁移工具用它和 `template` 中的资源初始化 PostgreSQL。如果本机有 `database.db`，则优先迁移该文件。真实账户、学生作答和本机配置不纳入版本控制。只有明确要清空现有数据库时才使用 `--recreate`。

界面文字在 `readability.css` 中统一放大。学生菜单提供作业、章节练习、答疑和错题集等入口，不再展示学习诊断页面。
