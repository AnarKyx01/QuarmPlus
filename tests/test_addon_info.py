"""Read-only addon information controls, tested without a GUI display."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from test_regressions import App, NS

class AddonInfoTests(unittest.TestCase):
    def setUp(self):
        self.app = App.__new__(App)
        self.app.hero_info = Mock()
        self.old_child = Mock()
        self.app.hero_info.winfo_children.return_value = [self.old_child]
        self.button = Mock()
        self.label = Mock()
        self.canvas = Mock()
        self.tk = SimpleNamespace(Button=self.button, Label=self.label, Canvas=Mock(return_value=self.canvas), RIGHT='right')
        mocked = patch.dict(NS, tk=self.tk)
        mocked.start()
        self.addCleanup(mocked.stop)

    def test_all_six_addons_have_summary_content(self):
        for addon in ('Zeal', 'QuarmTool', 'PQ Companion', 'QuarmPlus', 'Quarm Patcher', 'KaichoFX'):
            with self.subTest(addon=addon):
                description, features, note = self.app.addon_information(addon)
                self.assertTrue(description)
                self.assertGreaterEqual(len(features), 2)
                self.assertTrue(note)

    def test_summary_replaces_art_area_without_destroying_it_and_back_restores(self):
        self.app.hero_home = Mock()
        self.app.logger_label = Mock()
        self.app.status_label = Mock()
        self.app.show_addon_info('Zeal')
        self.assertEqual(self.app.active_addon_info, 'Zeal')
        self.old_child.destroy.assert_called_once()
        self.app.hero_info.place.assert_called_once_with(relx=0, rely=0, relwidth=1, relheight=1)
        self.app.hero_info.lift.assert_called_once()
        self.assertIn('Zeal', [c.kwargs.get('text') for c in self.label.call_args_list])
        self.app.show_addon_info('QuarmTool')
        self.assertEqual(self.app.active_addon_info, 'QuarmTool')
        back = self.button.call_args.kwargs['command']
        back()
        self.assertIsNone(self.app.active_addon_info)
        self.app.hero_info.place_forget.assert_called_once()
        self.app.hero_home.destroy.assert_not_called()
        self.app.logger_label.configure.assert_not_called()
        self.app.status_label.configure.assert_not_called()

    def test_info_icon_activates_by_mouse_keyboard_and_space(self):
        self.app.show_addon_info = Mock()
        result = self.app.add_info_button(Mock(), 'KaichoFX')
        self.assertIs(result, self.canvas)
        self.assertEqual(self.canvas.create_oval.call_count, 3)
        self.assertEqual(self.tk.Canvas.call_args.kwargs['bg'], 'black')
        face = self.canvas.create_oval.call_args_list[0]
        self.assertEqual(face.kwargs['tags'], 'button-face')
        self.assertEqual(face.kwargs['fill'], '#0078D4')
        x1, y1, x2, y2 = face.args
        self.assertEqual(x2-x1, y2-y1)
        events = dict(c.args for c in self.canvas.bind.call_args_list)
        for event in ('<Button-1>', '<Return>', '<space>'):
            events[event](None)
        self.assertEqual(self.app.show_addon_info.call_count, 3)
        self.app.show_addon_info.assert_called_with('KaichoFX')

    def test_every_addon_row_wires_the_info_button(self):
        self.tk.Frame = Mock(return_value=Mock())
        self.tk.ARC = 'arc'
        self.tk.X, self.tk.Y, self.tk.LEFT, self.tk.BOTH = 'x', 'y', 'left', 'both'
        self.app.add_info_button = Mock()
        self.app.addon_row(Mock(), 'AnarKyx01/QuarmPlus', 'QuarmPlus')
        self.assertEqual(self.app.add_info_button.call_args.args[1], 'QuarmPlus')

    def test_globe_is_circular_with_keyboard_and_hover(self):
        self.tk.Frame = Mock(return_value=Mock())
        self.tk.ARC = 'arc'
        self.tk.X, self.tk.Y, self.tk.LEFT, self.tk.BOTH = 'x', 'y', 'left', 'both'
        self.app.open_addon_page = Mock()
        self.app.add_info_button = Mock()
        self.app.addon_row(Mock(), 'CoastalRedwood/Zeal', 'Zeal')
        self.assertEqual(self.tk.Canvas.call_args.kwargs['bg'], 'black')
        face = self.canvas.create_oval.call_args_list[0]
        self.assertEqual(face.kwargs['tags'], 'button-face')
        x1, y1, x2, y2 = face.args
        self.assertEqual(x2-x1, y2-y1)
        events = dict(c.args for c in self.canvas.bind.call_args_list)
        events['<Button-1>'](None)
        events['<Return>'](None)
        events['<space>'](None)
        self.assertEqual(self.app.open_addon_page.call_count, 3)
        events['<Enter>'](None)
        self.canvas.itemconfigure.assert_called_with('button-face', fill='#106EBE')
        events['<Leave>'](None)
        self.canvas.itemconfigure.assert_called_with('button-face', fill='#0078D4')
        events['<FocusIn>'](None)
        self.canvas.itemconfigure.assert_called_with('button-face', outline='white', width=1)

    def test_color_key_uses_same_palette_in_order(self):
        self.tk.Frame = Mock(return_value=Mock())
        self.tk.X, self.tk.LEFT = 'x', 'left'
        self.app.left_frame = Mock()
        self.app.sidebar_section_padding = (5, 25)
        self.app.create_color_key()
        swatches = [c.kwargs['bg'] for c in self.tk.Frame.call_args_list if c.kwargs.get('width') == 13]
        self.assertEqual(swatches, ['#0078D4', '#FFFF00', '#FF4040', '#FF9913', '#008000', '#666666'])
        labels = [c.kwargs['text'] for c in self.label.call_args_list]
        self.assertEqual(labels, ['Color Key'] + [entry[2] for entry in self.app.status_palette().values()])
        self.assertEqual(self.app.status_button_style('ui_installed')['bg'], '#008000')
        self.assertEqual(self.app.status_button_style('missing')['bg'], '#FF4040')

    def test_links_start_collapsed_and_color_key_is_created_separately(self):
        from test_regressions import Var
        a = self.app
        self.tk.Frame = Mock(side_effect=lambda *args, **kwargs: Mock())
        self.tk.Label = Mock(side_effect=lambda *args, **kwargs: Mock())
        self.tk.Button = Mock(side_effect=lambda *args, **kwargs: Mock())
        self.tk.X, self.tk.Y, self.tk.LEFT, self.tk.BOTH = 'x', 'y', 'left', 'both'
        a.left_frame = Mock()
        a.left_frame.winfo_children.return_value = []
        a.section_frames = {}
        a.section_states = {}
        a.sidebar_section_padding = (5, 25)
        a.zeal_dir = Var('')
        a.is_ui_installed = Mock(return_value=False)
        a.addon_row = Mock(side_effect=lambda *args: Mock())
        a.add_version_arrow = Mock()
        a.create_color_key = Mock()
        for method in ('update_dir_buttons', 'update_patcher_button', 'update_pqcompanion_button', 'update_kaichofx_button'):
            setattr(a, method, Mock())
        a.create_sections()
        a.section_frames['Links'][1].pack.assert_not_called()
        a.section_frames['Utilities'][1].pack.assert_not_called()
        a.create_color_key.assert_called_once()
        self.assertIn('▶ Links', [c.kwargs.get('text') for c in self.tk.Label.call_args_list])
        a.section_states['Links'] = True
        a.create_sections()
        a.section_frames['Links'][1].pack.assert_called_once()
        self.assertIn('▼ Links', [c.kwargs.get('text') for c in self.tk.Label.call_args_list])

    def test_visible_circle_gaps_are_equal_without_changing_total_row_width(self):
        self.tk.Frame = Mock(side_effect=lambda *args, **kwargs: Mock())
        self.tk.ARC = 'arc'
        self.tk.X, self.tk.Y, self.tk.LEFT, self.tk.BOTH = 'x', 'y', 'left', 'both'
        globe, info = Mock(), Mock()
        self.tk.Canvas = Mock(side_effect=[globe, info])
        self.app.addon_row(Mock(), 'CoastalRedwood/Zeal', 'Zeal')
        gw, iw = [call.kwargs['width'] for call in self.tk.Canvas.call_args_list]
        gp, ip = [b.pack.call_args.kwargs['padx'][0] for b in (globe, info)]
        gx1, gy1, gx2, gy2 = globe.create_oval.call_args_list[0].args
        ix1, iy1, ix2, iy2 = info.create_oval.call_args_list[0].args
        self.assertEqual(ip + ix1, 5)
        self.assertEqual(iw - ix2 + gp + gx1, 5)
        self.assertEqual((gx2-gx1, gy2-gy1), (ix2-ix1, iy2-iy1))
        self.assertEqual(gy1, iy1)
        self.assertEqual(gw + gp + iw + ip, 54)
