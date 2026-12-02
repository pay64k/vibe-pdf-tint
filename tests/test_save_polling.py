import queue
import sys
import types
import unittest
from unittest.mock import patch


pymupdf_stub = types.ModuleType("pymupdf")
pil_stub = types.ModuleType("PIL")
pil_stub.Image = types.ModuleType("PIL.Image")
pil_stub.ImageTk = types.ModuleType("PIL.ImageTk")
tkinterdnd2_stub = types.ModuleType("tkinterdnd2")
tkinterdnd2_stub.DND_FILES = "DND_FILES"
tkinterdnd2_stub.TkinterDnD = object
with patch.dict(
    sys.modules,
    {
        "pymupdf": pymupdf_stub,
        "PIL": pil_stub,
        "tkinterdnd2": tkinterdnd2_stub,
    },
):
    from tint import TintApp


class FakeRoot:
    def __init__(self):
        self.callbacks = []

    def after(self, delay, callback):
        self.callbacks.append((delay, callback))


class FakeStatus:
    def set(self, _value):
        pass


class SavePollingTests(unittest.TestCase):
    def test_polling_continues_after_consuming_save_result(self):
        app = TintApp.__new__(TintApp)
        app.root = FakeRoot()
        app.save_results = queue.Queue()
        app.save_results.put((True, "first.pdf"))
        app.saving = True
        app.status_var = FakeStatus()
        shown_dialogs = []
        app.set_controls_enabled = lambda _enabled: None
        app.show_saved_dialog = shown_dialogs.append

        app.check_save_result()

        self.assertEqual(len(app.root.callbacks), 1)
        self.assertIs(app.root.callbacks[0][1].__self__, app)

        app.saving = True
        app.save_results.put((True, "second.pdf"))
        app.root.callbacks[0][1]()

        self.assertFalse(app.saving)
        self.assertEqual(
            [path.name for path in shown_dialogs], ["first.pdf", "second.pdf"]
        )
        self.assertEqual(len(app.root.callbacks), 2)
        self.assertTrue(all(delay == 100 for delay, _ in app.root.callbacks))


if __name__ == "__main__":
    unittest.main()
