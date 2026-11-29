"""Build the bundled SQL fixture or encode a new query with the same E5 model."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
import onnxruntime as ort
from docx import Document
from pypdf import PdfReader
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
DOCUMENTS = [
    ("travel.pdf", "Командировки сотрудников", 2, "staff"),
    ("forms.docx", "Справочник форм", 1, "staff"),
    ("finance.docx", "Инструкция бухгалтерии", 1, "finance"),
]
# Keys identify one expected supporting section per question.
QUESTIONS = [
    ("Сколько у меня времени, чтобы отчитаться после поездки?", "travel.pdf:2:1"),
    ("КМ-04", "forms.docx:1:1"),
    ("Чем подтвердить поездку, если проездной документ пропал?", "travel.pdf:3:1"),
    ("Какие бумаги нужны, чтобы мне вернули деньги за гостиницу?", "forms.docx:3:1"),
]


def sections(path):
    if path.suffix == ".pdf":
        for number, page in enumerate(PdfReader(path).pages, 1):
            lines = [line.strip() for line in page.extract_text().splitlines() if line.strip()]
            # Running header and footer of the example travel policy.
            if lines and lines[0].startswith("УЧЕБНЫЙ РЕГЛАМЕНТ"):
                lines.pop(0)
            if lines and lines[-1].startswith("Командировки сотрудников   •"):
                lines.pop()
            yield f"стр. {number}", " ".join(lines)
        return
    heading, body = "Начало документа", []
    for paragraph in Document(path).paragraphs:
        if paragraph.style.name.startswith("Heading"):
            if body:
                yield heading, " ".join([heading, *body])
            heading, body = paragraph.text, []
        elif paragraph.text.strip():
            body.append(paragraph.text.strip())
    if body:
        yield heading, " ".join([heading, *body])


class Encoder:
    def __init__(self, model_dir):
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model_dir / "encoder.onnx"), options,
                                           providers=["CPUExecutionProvider"])

    def chunks(self, text):
        offsets = self.tokenizer.encode(text, add_special_tokens=False).offsets
        for start in range(0, len(offsets), 260):
            window = offsets[start:start + 300]
            yield text[window[0][0]:window[-1][1]]
            if start + len(window) == len(offsets):
                break

    def vector(self, text):
        ids = np.array([self.tokenizer.encode(text).ids], dtype=np.int64)
        if ids.shape[1] > 512:
            raise ValueError("Превышен предел E5 в 512 токенов")
        inputs = {"input_ids": ids, "attention_mask": np.ones_like(ids),
                  "token_type_ids": np.zeros_like(ids)}
        hidden = self.session.run(None, {i.name: inputs[i.name] for i in self.session.get_inputs()})[0]
        # One unpadded sequence per call, hence every token enters the mean.
        pooled = hidden[0].mean(axis=0)
        normalized = pooled / np.linalg.norm(pooled)
        assert normalized.shape == (384,)
        return "[" + ",".join(f"{v:.7f}" for v in normalized) + "]"


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def build(encoder):
    sql = ["BEGIN;", "SET LOCAL standard_conforming_strings = on;"]
    for filename, title, version, audience in DOCUMENTS:
        path = ROOT / "documents" / filename
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        # Rebuild this document in one transaction, including removed chunks.
        sql.append(f"DELETE FROM chunks WHERE source_file = {literal(filename)};")
        for section, (locator, text) in enumerate(sections(path), 1):
            for part, chunk in enumerate(encoder.chunks(text), 1):
                key = f"{filename}:{section}:{part}"
                values = (key, filename, title, version, checksum, locator, audience, chunk,
                          encoder.vector("passage: " + chunk))
                sql.append("INSERT INTO chunks (id, source_file, title, version, sha256, locator, "
                           "audience, body, embedding) VALUES (" + ", ".join(map(literal, values)) + ");")
    sql.append("DELETE FROM demo_questions;")
    for index, (question, expected) in enumerate(QUESTIONS, 1):
        values = (index, question, expected, encoder.vector("query: " + question))
        sql.append("INSERT INTO demo_questions (id, question, expected, embedding) VALUES ("
                   + ", ".join(map(literal, values)) + ");")
    sql.append("COMMIT;")
    (ROOT / "sql/02-data.sql").write_text("\n".join(sql) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--query", help="Вывести SQL для нового вопроса от сотрудника")
    args = parser.parse_args()
    encoder = Encoder(args.model_dir)
    if args.query:
        vec = encoder.vector("query: " + args.query)
        print(f"SELECT * FROM search_chunks({literal(args.query)}, {literal(vec)}, 'staff');")
    else:
        build(encoder)
