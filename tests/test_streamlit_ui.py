import unittest
import uuid
from pathlib import Path

from streamlit.testing.v1 import AppTest


class StreamlitDemoTests(unittest.TestCase):
    def test_demo_login_and_buyer_workspace_render(self):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path), default_timeout=90).run(timeout=90)
        self.assertFalse(app.exception)
        self.assertIsNotNone(app.button(key="landing-quick-Whitefield"))
        app.button(key="public-signup").click().run(timeout=90)
        self.assertFalse(app.exception)
        fields = {widget.label: widget for widget in app.text_input}
        fields["Full name"].set_value("UI Test Buyer")
        fields["Email"].set_value(f"ui.test.{uuid.uuid4().hex[:8]}@propclue-qa.in")
        fields["Password"].set_value("ui-test-password")
        next(button for button in app.button if button.label == "Create account" and button.key != "public-signup").click().run(timeout=90)
        self.assertFalse(app.exception)
        self.assertFalse(app.error, [e.value for e in app.error])
        analytics = next(box for box in app.checkbox if box.label == "Use my activity to improve PropClue")
        self.assertFalse(analytics.value, "Consent must start unticked")
        next(button for button in app.button if button.label == "Start exploring").click().run(timeout=90)
        self.assertFalse(app.exception)
        # The map opens first, with its filters and area checklist in the sidebar.
        self.assertTrue(any(box.label == "Centre the map on" for box in app.sidebar.selectbox))
        self.assertTrue(any(box.key and box.key.startswith("map-area-") for box in app.sidebar.checkbox))
        self.assertTrue(all(box.value for box in app.sidebar.checkbox if box.key and box.key.startswith("map-area-")))


if __name__ == "__main__":
    unittest.main()
