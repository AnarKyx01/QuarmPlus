"""Display-independent checks for the sidebar's scroll and disclosure logic."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

tree = ast.parse((Path(__file__).resolve().parents[1] / 'QuarmPlus.py').read_text(encoding='utf-8'))
app = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ModernLoadingScreen')
names = {'resize_sidebar', 'sync_sidebar_scroll', 'scroll_sidebar', 'toggle_section', 'add_version_arrow', 'sidebar_layout'}
ns = {'tk': SimpleNamespace(X='x')}
exec(compile(ast.Module(body=[n for n in app.body if isinstance(n, ast.FunctionDef) and n.name in names],
                        type_ignores=[]), 'sidebar-test', 'exec'), ns)


class SidebarTests(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(left_canvas=Mock(), left_frame=Mock(), left_window=1)
        self.app.left_canvas.winfo_width.return_value = 255
        self.app.left_canvas.winfo_height.return_value = 800
        self.app.sync_sidebar_scroll = lambda: ns['sync_sidebar_scroll'](self.app)

    def test_section_gutters_match_without_shrinking_addon_buttons(self):
        outer, sidebar, canvas, (left, right) = ns['sidebar_layout']()
        self.assertEqual(outer + left, right)
        self.assertEqual(canvas - left - right, 279 - 5 - 5)
        self.assertEqual(sidebar - canvas, 294 - 279)

    def test_section_padding_is_used_by_all_sidebar_sections(self):
        create_sections = next(n for n in app.body if isinstance(n, ast.FunctionDef) and n.name == 'create_sections')
        calls = [n for n in ast.walk(create_sections) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute) and n.func.attr == 'pack'
                 and isinstance(n.func.value, ast.Name) and n.func.value.id == 'sf']
        self.assertEqual(len(calls), 1)
        padding = next(k.value for k in calls[0].keywords if k.arg == 'padx')
        self.assertEqual(ast.unparse(padding), 'self.sidebar_section_padding')

    def test_short_content_remains_top_aligned(self):
        self.app.left_frame.winfo_height.return_value = 650
        self.app.sync_sidebar_scroll()
        self.app.left_canvas.configure.assert_called_once_with(scrollregion=(0, 0, 255, 800))
        self.app.left_canvas.yview_moveto.assert_called_once_with(0)
        ns['scroll_sidebar'](self.app, SimpleNamespace(delta=120))
        self.app.left_canvas.yview_scroll.assert_not_called()

    def test_overflow_allows_scrolling(self):
        self.app.left_frame.winfo_height.return_value = 950
        self.app.sync_sidebar_scroll()
        self.app.left_canvas.configure.assert_called_once_with(scrollregion=(0, 0, 255, 950))
        self.app.left_canvas.yview_moveto.assert_not_called()
        ns['scroll_sidebar'](self.app, SimpleNamespace(delta=-120))
        self.app.left_canvas.yview_scroll.assert_called_once_with(1, 'units')

    def test_resize_fills_sidebar_width(self):
        self.app.left_frame.winfo_height.return_value = 650
        ns['resize_sidebar'](self.app, SimpleNamespace(width=255))
        self.app.left_canvas.itemconfigure.assert_called_once_with(1, width=255)

    def test_utilities_default_and_explicit_preference(self):
        self.app.section_states = {}
        self.app.section_frames = {'Utilities': (Mock(), Mock()), 'Links': (Mock(), Mock())}
        self.app.save_settings = Mock()
        ns['toggle_section'](self.app, 'Utilities')
        self.assertTrue(self.app.section_states['Utilities'])
        ns['toggle_section'](self.app, 'Utilities')
        self.assertFalse(self.app.section_states['Utilities'])
        ns['toggle_section'](self.app, 'Links')
        self.assertTrue(self.app.section_states['Links'])
        ns['toggle_section'](self.app, 'Links')
        self.assertFalse(self.app.section_states['Links'])
        self.app.section_states['Links'] = True
        ns['toggle_section'](self.app, 'Links')
        self.assertFalse(self.app.section_states['Links'])


if __name__ == '__main__':
    unittest.main()
