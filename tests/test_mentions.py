import unittest

from switchboard import mentions


class MentionTests(unittest.TestCase):
    def test_complete_usernames_and_punctuation(self):
        self.assertEqual(mentions.usernames("Hello @Bob, @alice! @two_words @hyphen-name"),
                         {"bob", "alice", "two_words", "hyphen-name"})

    def test_no_partial_names_email_addresses_or_invalid_names(self):
        message = "bob@example.com x@bob @@bob @b @abcdefghijklmnopqrstu @bobé é@bob"
        self.assertEqual(mentions.usernames(message), set())
        self.assertEqual(mentions.usernames("@bob_more @bob-"), {"bob_more", "bob-"})