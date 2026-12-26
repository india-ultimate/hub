"""A college ID whose images were removed reads as expired, not as done."""

import datetime

import pytest

from server.core.models import CollegeId, Guardianship, Player
from server.tests.localserver import APP_URL
from server.tests.test_registration_integration import RegistrationPageCase
from server.utils import today


@pytest.mark.django_db(transaction=True)
class TestCollegeIdPageIntegration(RegistrationPageCase):
    def student(self) -> Player:
        p = self.player("Ravi", "Student", entry=False)
        p.occupation = "College-Student"
        p.save()
        return p

    def test_an_inactive_card_says_its_images_were_removed(self) -> None:
        p = self.student()
        CollegeId.objects.create(
            player=p,
            expiry=today() - datetime.timedelta(days=60),
            card_front="",
            card_back="",
            images_removed_at=today() - datetime.timedelta(days=29),
        )
        self.sign_in_as(p.user)
        self.open(f"{APP_URL}/college-id/{p.id}")
        self.assert_text("images removed")
        self.assert_element_absent('a:contains("View Front")')

    def test_an_expired_card_with_images_says_expired(self) -> None:
        p = self.student()
        CollegeId.objects.create(
            player=p,
            expiry=today() - datetime.timedelta(days=5),
            card_front="college_ids/f.jpg",
            card_back="college_ids/b.jpg",
        )
        self.sign_in_as(p.user)
        self.open(f"{APP_URL}/college-id/{p.id}")
        self.assert_text("Expired")
        # Graduates keep being asked for a card until they change occupation.
        self.assert_text("Finished college?")
        self.assert_element(
            f'a[href="/edit/registration/{p.id}"]:contains("change your occupation")'
        )

    def test_a_current_card_does_not_ask_about_graduating(self) -> None:
        p = self.student()
        CollegeId.objects.create(
            player=p,
            expiry=today() + datetime.timedelta(days=90),
            card_front="college_ids/f.jpg",
            card_back="college_ids/b.jpg",
        )
        self.sign_in_as(p.user)
        self.open(f"{APP_URL}/college-id/{p.id}")
        self.assert_element('a:contains("View Front")')
        self.assert_text_not_visible("Finished college?")

    def test_a_student_with_no_card_can_say_they_graduated(self) -> None:
        p = self.student()
        self.sign_in_as(p.user)
        self.open(f"{APP_URL}/college-id/{p.id}")
        self.assert_element(
            f'a[href="/edit/registration/{p.id}"]:contains("change your occupation")'
        )

    def test_a_wards_page_does_not_offer_the_occupation_change(self) -> None:
        # A ward's profile form has no occupation field to change.
        p = self.student()
        p.date_of_birth = today().replace(year=today().year - 16)
        p.save()
        Guardianship.objects.create(user=self.admin, player=p, relation="MO")
        self.sign_in_as(p.user)
        self.open(f"{APP_URL}/college-id/{p.id}")
        self.assert_text("Upload College ID Card's Front Side")
        self.assert_text_not_visible("Finished college?")

    def test_changing_occupation_removes_the_college_id_step(self) -> None:
        p = self.student()
        # The profile form needs these, as a real signup would have them.
        p.state_ut = "KA"
        p.educational_institution = "Some College"
        p.save()
        p.user.phone = "+919998887776"
        p.user.save()
        CollegeId.objects.create(
            player=p,
            expiry=today() - datetime.timedelta(days=5),
            card_front="college_ids/f.jpg",
            card_back="college_ids/b.jpg",
        )
        self.sign_in_as(p.user)
        self.open(f"{APP_URL}/college-id/{p.id}")
        self.assert_element(
            '//ol[.//*[contains(., "Commentary info")]]//li[contains(., "College ID")]'
        )
        self.click('a:contains("change your occupation")')
        occupation = 'select[name="occupation"]'
        # The form fills itself from the profile first; choose after that.
        self.wait_for_attribute(occupation, "value", "College-Student")
        self.select_option_by_value(occupation, "Other")
        # Firefox's driver doesn't send the input event the form listens for.
        self.execute_script(
            f"document.querySelector('{occupation}')"
            ".dispatchEvent(new Event('input', {bubbles: true}))"
        )
        self.click('button[type="submit"]:contains("Submit")')
        for _ in range(50):
            p.refresh_from_db()
            if p.occupation == "Other":
                break
            self.sleep(0.2)
        self.assertEqual("Other", p.occupation)
        self.open(f"{APP_URL}/college-id/{p.id}")
        stepper = '//ol[.//*[contains(., "Commentary info")]]'
        self.assert_element(stepper)
        self.assert_element_absent(f'{stepper}//li[contains(., "College ID")]')
        self.assert_text_not_visible("Finished college?")
