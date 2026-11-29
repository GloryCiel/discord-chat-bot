import unittest

from src.services.chat_rate_limit import RateLimitResult, UserRateLimiter


class UserRateLimiterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 0.0
        self.limiter = UserRateLimiter(
            max_messages=2, window_seconds=60.0, clock=lambda: self.now
        )

    def test_messages_within_the_limit_are_allowed(self) -> None:
        self.assertTrue(self.limiter.check(100).allowed)
        self.assertTrue(self.limiter.check(100).allowed)

    def test_message_over_the_limit_is_rejected_with_a_wait(self) -> None:
        self.limiter.check(100)
        self.now = 10.0
        self.limiter.check(100)
        self.now = 20.0

        result = self.limiter.check(100)

        self.assertEqual(
            result,
            RateLimitResult(
                allowed=False, retry_after_seconds=40.0, first_rejection=True
            ),
        )

    def test_only_the_first_rejection_in_a_row_is_marked(self) -> None:
        self.limiter.check(100)
        self.limiter.check(100)

        self.assertTrue(self.limiter.check(100).first_rejection)
        self.assertFalse(self.limiter.check(100).first_rejection)

    def test_limit_frees_up_as_old_messages_leave_the_window(self) -> None:
        self.limiter.check(100)
        self.now = 30.0
        self.limiter.check(100)
        self.assertFalse(self.limiter.check(100).allowed)

        self.now = 60.0

        self.assertTrue(self.limiter.check(100).allowed)
        self.assertFalse(self.limiter.check(100).allowed)

    def test_rejection_is_marked_again_after_an_allowed_message(self) -> None:
        self.limiter.check(100)
        self.limiter.check(100)
        self.limiter.check(100)
        self.now = 60.0
        self.limiter.check(100)
        self.limiter.check(100)

        self.assertTrue(self.limiter.check(100).first_rejection)

    def test_users_are_limited_separately(self) -> None:
        self.limiter.check(100)
        self.limiter.check(100)

        self.assertFalse(self.limiter.check(100).allowed)
        self.assertTrue(self.limiter.check(200).allowed)

    def test_zero_turns_the_limit_off(self) -> None:
        limiter = UserRateLimiter(max_messages=0, clock=lambda: self.now)

        for _ in range(100):
            self.assertTrue(limiter.check(100).allowed)
