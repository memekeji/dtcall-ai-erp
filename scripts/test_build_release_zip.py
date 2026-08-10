import unittest

from scripts.build_release_zip import is_python_release_file


class PythonReleaseFileSelectionTests(unittest.TestCase):
    def test_excludes_independent_non_python_projects_and_recovery_artifacts(self):
        excluded_paths = (
            'go-react-mysql-rewrite/backend/main.go',
            '_recovery_go_react_rewrite/frontend/package.json',
            '官网-独立项目/package.json',
            '.merge-backup/legacy.txt',
        )

        for path in excluded_paths:
            with self.subTest(path=path):
                self.assertFalse(is_python_release_file(path))

    def test_keeps_django_source_assets_and_deployment_files(self):
        included_paths = (
            'apps/customer/views.py',
            'dtcall/settings.py',
            'templates/customer/customer_list.html',
            'static/js/app.js',
            'docker-compose.yml',
            'requirements.txt',
        )

        for path in included_paths:
            with self.subTest(path=path):
                self.assertTrue(is_python_release_file(path))


if __name__ == '__main__':
    unittest.main()
