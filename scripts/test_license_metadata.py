import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LicenseMetadataTests(unittest.TestCase):
    def test_license_and_readme_describe_internal_noncommercial_use(self):
        self.assertTrue((ROOT / 'LICENSE').is_file())
        license_text = (ROOT / 'LICENSE').read_text(encoding='utf-8').lower()
        readme = (ROOT / 'README.md').read_text(encoding='utf-8').lower()
        section = readme.split('## 许可证', 1)[1].split('\n## ', 1)[0]

        for term in ('内部开发', '评估', '测试', '生产', '对外提供', '收费交付', '代客户'):
            with self.subTest(term=term):
                self.assertIn(term, license_text)
        self.assertNotIn('遵循mit许可证开源', section)
        self.assertIn('商业授权', section)


if __name__ == '__main__':
    unittest.main()
