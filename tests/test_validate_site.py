"""scripts/validate_site.py 가 깨진 데이터를 실제로 막는지 확인."""
import datetime as dt
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import validate_site as vs  # noqa: E402


def deadlines(*items, updated="2027-01-04"):
    return {"updated": updated, "items": list(items)}


def item(**extra):
    return {"abbr": "X", "edition": "2027", "kind": "논문", "date": "2027-02-01", **extra}


class ValidateTest(unittest.TestCase):
    def test_current_site_is_valid(self):
        self.assertEqual(vs.check_pages(), [])
        for name, var in vs.ASSETS.items():
            with self.subTest(asset=name):
                d = vs.parse_asset((vs.DOCS / "assets" / f"{name}.js").read_text(encoding="utf-8"), var)
                self.assertEqual(vs.CHECKS[name](d), [])
                self.assertGreater(vs.size(name, d), 0)

    def test_every_deadline_note_has_an_english_text(self):
        d = vs.parse_asset((vs.DOCS / "assets/deadlines.js").read_text(encoding="utf-8"), "KIISE_DEADLINES")
        i18n = (vs.DOCS / "assets/i18n.js").read_text(encoding="utf-8")
        english = i18n[i18n.index("\n  en: {"):]
        self.assertEqual({i["note"] for i in d["items"] if i.get("note") and f'"{i["note"]}":' not in english}, set())

    def test_truncated_asset_is_rejected(self):
        for text in ("", "window.KIISE_X = {", 'window.KIISE_X = {"a": 1', 'window.KIISE_Y = {"a": 1};\n'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                vs.parse_asset(text, "KIISE_X")
        self.assertEqual(vs.parse_asset('// c\nwindow.KIISE_X = {"a": 1};\n', "KIISE_X"), {"a": 1})

    def test_bad_deadlines(self):
        self.assertEqual(vs.check_deadlines(deadlines(item())), [])
        for bad in (item(date="2027-02-30"), item(date=""), item(kind="?"), item(abbr=""),
                    item(time="25:00"), item(tz="XYZ")):
            with self.subTest(bad=bad):
                self.assertTrue(vs.check_deadlines(deadlines(bad)))
        self.assertTrue(vs.check_deadlines(deadlines(item(), item())))       # listed twice
        self.assertTrue(vs.check_deadlines(deadlines()))                     # empty
        self.assertTrue(vs.check_deadlines(deadlines(item(), updated="")))

    def test_auto_detected_korea_entry_without_dates_is_allowed(self):
        base = {"abbr": "X", "edition": "2028", "country": "JP", "start": "", "end": "", "site": "https://x.org/"}
        ok = {"specialWatch": ["X"], "items": [base]}
        self.assertEqual(vs.check_korea(ok), [])
        for bad in ({"start": "2028-1-1"}, {"country": "US"}, {"site": "javascript:alert(1)"},
                    {"start": "2028-02-02", "end": "2028-02-01"}):
            with self.subTest(bad=bad):
                self.assertTrue(vs.check_korea({"specialWatch": ["X"], "items": [{**base, **bad}]}))

    def test_publication_counts_must_match_years(self):
        d = {"retrieved": "2027-01-02", "years": [2024, 2025], "records": [{"abbr": "X", "counts": [1, 2]}]}
        self.assertEqual(vs.check_publications(d), [])
        for counts in ([1], [1, None], [1, -2], None):
            d["records"][0]["counts"] = counts
            self.assertTrue(vs.check_publications(json.loads(json.dumps(d))))

    def test_sudden_loss_of_entries(self):
        many = deadlines(*[item(abbr=str(n)) for n in range(100)])
        self.assertEqual(vs.check_drop("deadlines", many, deadlines(*many["items"][:71])), [])
        self.assertTrue(vs.check_drop("deadlines", many, deadlines(*many["items"][:69])))
        moved = ({"items": [1, 2], "past": []}, {"items": [], "past": [1, 2]})     # archiving is not a loss
        self.assertEqual(vs.check_drop("korea", *moved), [])

    def test_stopped_updates_are_noticed(self):
        day = dt.date(2027, 1, 14)
        self.assertEqual(vs.check_age("deadlines", deadlines(updated="2027-01-04"), day), [])
        self.assertTrue(vs.check_age("deadlines", deadlines(updated="2027-01-03"), day))

    def test_calendar_feeds_match_the_deadlines(self):
        items = vs.parse_asset((vs.DOCS / "assets/deadlines.js").read_text(encoding="utf-8"), "KIISE_DEADLINES")["items"]
        self.assertEqual(vs.check_feeds(items), [])
        self.assertTrue(vs.check_feeds(items[1:]))

    def test_bad_change_entry_is_rejected(self):
        good = {"on": "2027-01-04", "type": "moved", "from": "2027-02-01", "date": "2027-02-03"}
        self.assertEqual(vs.check_deadlines({**deadlines(item()), "changes": [good]}), [])
        for bad in ({**good, "type": "?"}, {**good, "on": ""}, {**good, "from": "soon"}):
            self.assertTrue(vs.check_deadlines({**deadlines(item()), "changes": [bad]}))


if __name__ == "__main__":
    unittest.main()
