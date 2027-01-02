import base64
import tempfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pytest
from seleniumbase import BaseCase

from server.core.models import User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server

PHOTO_INPUT = 'input[aria-label="Change profile picture"]'
# A 1x1 PNG
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)
COUNT_UPLOADS = """window.__uploads = 0;
const before = window.fetch;
window.fetch = (...args) => {
  if (String(args[0]).endsWith("/api/profile-pic")) window.__uploads += 1;
  return before(...args);
};"""
# True when nothing cancelled the click, so the file picker would open
CLICK_PHOTO_INPUT = f"""return document.querySelector('{PHOTO_INPUT}').dispatchEvent(
  new MouseEvent("click", {{bubbles: true, cancelable: true}})
);"""
# Counting a big photo's pixels takes a moment; make it take 2s.
SLOW_PIXEL_COUNT = """const Real = window.Image;
window.Image = function () {
  const image = new Real();
  Object.defineProperty(image, "onload", {
    set(done) { image.addEventListener("load", () => setTimeout(done, 2000)); }
  });
  return image;
};"""


@pytest.mark.django_db(transaction=True)
class TestProfilePictureIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as
    slow_requests = test_ui.TestIntegration.slow_requests

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    @contextmanager
    def dashboard_with_a_photo(self) -> Iterator[str]:
        """The dashboard open, uploads held for 8s and counted, and a photo to pick."""
        user = User.objects.create(username="ananya", first_name="Ananya", last_name="Rao")
        create_player(user)
        self.sign_in_as(user)
        self.slow_requests("/api/profile-pic", 8000)
        self.open(f"{APP_URL}/dashboard")
        self.wait_for_element_present(PHOTO_INPUT, timeout=10)
        self.execute_script(COUNT_UPLOADS)
        with tempfile.TemporaryDirectory() as folder:
            photo = Path(folder) / "me.png"
            photo.write_bytes(PIXEL)
            yield str(photo)

    def uploads(self) -> int:
        return int(self.execute_script("return window.__uploads"))

    def test_keyboard_focus_stays_on_the_photo_input_while_it_uploads(self) -> None:
        with self.dashboard_with_a_photo() as photo:
            # A keyboard user tabs to the input before picking a file
            self.execute_script(f"document.querySelector('{PHOTO_INPUT}').focus()")
            self.find_element(PHOTO_INPUT).send_keys(photo)
            self.assert_text("Uploading", timeout=5)
            self.sleep(0.5)
            label = self.execute_script("return document.activeElement.getAttribute('aria-label')")
            self.assertEqual(label, "Change profile picture")

    def test_a_photo_picked_mid_upload_is_neither_sent_nor_kept(self) -> None:
        with self.dashboard_with_a_photo() as photo:
            self.assertTrue(
                self.execute_script(CLICK_PHOTO_INPUT), "the file picker should open when idle"
            )
            self.find_element(PHOTO_INPUT).send_keys(photo)
            self.assert_text("Uploading", timeout=5)
            self.find_element(PHOTO_INPUT).send_keys(photo)
            self.sleep(0.5)
            self.assertEqual(self.uploads(), 1)
            # Left empty, so picking the same photo after the upload still sends it.
            self.assertEqual(self.get_attribute(PHOTO_INPUT, "value"), "")
            self.assertFalse(
                self.execute_script(CLICK_PHOTO_INPUT), "the file picker should not open mid-upload"
            )

    def test_a_photo_picked_while_the_first_is_checked_is_not_sent(self) -> None:
        with self.dashboard_with_a_photo() as photo:
            self.execute_script(SLOW_PIXEL_COUNT)
            self.find_element(PHOTO_INPUT).send_keys(photo)
            self.sleep(0.3)
            self.find_element(PHOTO_INPUT).send_keys(photo)
            self.sleep(3)
            self.assertEqual(self.uploads(), 1)
