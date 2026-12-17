"""Pairing tickets are single-use and expire. No Flask required."""

from __future__ import annotations

import unittest

from vision.session_manager import SessionManager


class PairTicketTests(unittest.TestCase):
    def test_complete_without_ticket_is_rejected(self) -> None:
        sessions = SessionManager("TXE1-7K2M")
        with self.assertRaises(PermissionError):
            sessions.create_session("Other", "")

    def test_ticket_is_single_use(self) -> None:
        sessions = SessionManager("TXE1-7K2M")
        self.assertIsNone(sessions.validate_pairing_code("WRONG-CODE"))
        ticket = sessions.validate_pairing_code("txe1-7k2m")
        self.assertTrue(ticket)
        first = sessions.create_session("Test", ticket or "")
        self.assertTrue(first.token)
        with self.assertRaises(PermissionError):
            sessions.create_session("Other", ticket or "")


if __name__ == "__main__":
    unittest.main()
