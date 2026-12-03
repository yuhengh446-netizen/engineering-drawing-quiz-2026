"""Validate the persisted numbering against original templates; export a reviewable map."""
import csv
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
from drawing_engine.engine import grading_config


def main():
    config = grading_config()
    with app.get_db() as conn:
        questions = conn.execute("""
            SELECT q.*, i.image_data FROM questions q
            LEFT JOIN question_images i ON i.id=q.image_id
            WHERE question_type='drawing' AND NOT q.retired ORDER BY display_order,id
        """).fetchall()
    codes, topics, exported = set(), set(), []
    for question in questions:
        mapping = app.drawing_mapping(question)
        assert mapping, f"Invalid mapping: {question['id']}"
        code, topic, sub = mapping["question_code"], mapping["topic_id"], mapping["sub_id"]
        assert code not in codes, f"Duplicate code: {code}"
        codes.add(code)
        topics.add(topic)
        template = Path(mapping["template_path"])
        source = app.BASE_DIR / question["source_key"]
        assert template.is_file() and source.is_file()
        assert bytes(question["image_data"]) == source.read_bytes(), code
        assert question["text"].startswith(f"习题 {code}："), code
        exported.append([code, question["id"], topic, sub, question["source_key"],
                         template.relative_to(app.DRAWING_TEMPLATE_ROOT).as_posix(), "通过"])
    for topic in topics:
        # Topic Num=3 is the original rotated two-question layout.
        count = {2: 2, 3: 2, 4: 4}[config.getint("Topic Num", topic)]
        assert {f"{topic}-{n}" for n in range(1, count + 1)} <= codes, topic
    hashes = json.loads((Path(__file__).parent / "source-hashes.json").read_text(encoding="utf-8-sig"))
    for name, digest in hashes.items():
        assert hashlib.sha256((app.DRAWING_ALGORITHM_ROOT / name).read_bytes()).hexdigest().upper() == digest
    output = Path(__file__).parent / "题号对应表.csv"
    with output.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["统一题号", "数据库记录ID", "算法习题号", "算法小题号",
                         "题库图片来源", "答案模板（相对模板根目录）", "校验结果"])
        writer.writerows(exported)
    print(json.dumps({"questions": len(codes), "template_topics": len(topics),
                      "unavailable_config_topics": sorted(set(config["Topic Num"]) - topics),
                      "source_hashes_unchanged": True, "mapping_audit": "passed"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
