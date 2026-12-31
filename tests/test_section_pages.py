"""섹션 페이지가 docs/index.html 과 어긋나지 않았는지 확인."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import build_section_pages as sp  # noqa: E402


class SectionPagesTest(unittest.TestCase):
    def test_pages_match_index(self):
        src = sp.INDEX.read_text(encoding="utf-8")
        for page, view, section, label in sp.pages(src):
            with self.subTest(page=page):
                self.assertEqual((sp.DOCS / page).read_text(encoding="utf-8"),
                                 sp.page_for(src, page, view, section, label),
                                 "python3 scripts/build_section_pages.py 를 실행하세요")

    def test_asset_versions_match_content(self):
        src = sp.INDEX.read_text(encoding="utf-8")
        self.assertEqual(src, sp.stamp_assets(src), "python3 scripts/build_section_pages.py 를 실행하세요")

    def test_data_written_by_workflows_is_not_stamped(self):
        for name in sp.AUTO_DATA:
            link = f'<script src="assets/{name}?v=1"></script>'
            self.assertEqual(sp.stamp_assets(link), link)
        self.assertNotIn("?v=1\"", sp.stamp_assets('<script src="assets/app.js?v=1"></script>'))


if __name__ == "__main__":
    unittest.main()
