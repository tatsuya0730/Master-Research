"""Command controls keep ordinary button semantics after visual replacement."""
from types import SimpleNamespace
import tkinter as tk
import unittest

from ui_controls import CutEdgeButton


class CutEdgeTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.calls = []
        self.button = CutEdgeButton(self.root, text='Start', command=lambda: self.calls.append('start'))
        self.button.pack()
        self.root.update_idletasks()

    def tearDown(self):
        self.root.update_idletasks()
        self.root.destroy()

    def test_keyboard_and_disabled_behavior(self):
        self.assertEqual(self.button.activate(), 'break')
        self.assertEqual(self.calls, ['start'])
        self.button.configure(state='disabled')
        self.button.activate()
        self.button.invoke()
        self.assertEqual(self.calls, ['start'])
        self.assertEqual(self.button['state'], 'disabled')
        self.button.configure(state='normal', text='Next', font=('Meiryo', 11), pady=4)
        self.button.invoke()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.button.cget('text'), 'Next')

    def test_release_outside_does_not_run_command(self):
        self.button.press()
        self.button.release(SimpleNamespace(x=-10, y=-10))
        self.assertEqual(self.calls, [])

    def test_hover_bindings_can_coexist_with_battle_hints(self):
        self.button.bind('<Enter>', lambda event: self.calls.append('hint'))
        binding = self.button.bind('<Enter>')
        self.assertIn('enter', binding)
        self.assertIn('lambda', binding)


if __name__ == '__main__':
    unittest.main()
