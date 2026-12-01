"""scripts/build_data.py 의 CSV 파싱 테스트.

실행: python3 -m unittest discover -s tests -v
"""
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import build_data as bd  # noqa: E402

HEADER = "번호,대분야,소분야,약칭,학회명,등급,비고\n"


class YearOfTest(unittest.TestCase):
    def test_year_from_number(self):
        self.assertEqual(bd.year_of("2024-S-001", "anything.csv"), "2024")

    def test_year_falls_back_to_filename(self):
        self.assertEqual(bd.year_of("", "excellent_sw_conferences_2016.csv"), "2016")

    def test_no_year_anywhere(self):
        self.assertEqual(bd.year_of("", "notes.csv"), "")


class ParseFileTest(unittest.TestCase):
    def _parse(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "excellent_sw_conferences_2024.csv"
            path.write_text(HEADER + body, encoding="utf-8-sig")
            records, deleted = [], []
            bd.parse_file(path, records, deleted)
        return records, deleted

    def test_active_row_becomes_record_with_subfield_name(self):
        records, deleted = self._parse("2024-S-001,AI,ML,NeurIPS,Neural Info,S,\n")
        self.assertEqual(deleted, [])
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual((rec["abbr"], rec["grade"], rec["year"]), ("NeurIPS", "S", "2024"))
        self.assertEqual(rec["subName"], "Machine Learning")

    def test_deleted_row_goes_to_deleted_list(self):
        records, deleted = self._parse("2024-A-002,CS,SE,FSE,Foundations,A,삭제\n")
        self.assertEqual(records, [])
        self.assertEqual([d["abbr"] for d in deleted], ["FSE"])

    def test_blank_and_short_rows_are_skipped(self):
        records, deleted = self._parse(",,,,,,\n2024-A-003,CS,SE\n2024-A-004,CS,SE,ICSE,Software Eng,A,\n")
        self.assertEqual([r["abbr"] for r in records], ["ICSE"])
        self.assertEqual(deleted, [])


if __name__ == "__main__":
    unittest.main()
