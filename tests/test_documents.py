import unittest

from mfgbench.documents import Archive, document_case, read_case, render_pages


class DocumentReview(unittest.TestCase):
    def test_hand_review(self):
        for codec in ("plain", "gzip"):
            self.assertEqual(read_case()["expected"], document_case(codec))

    def test_sharing_is_private_and_ordered(self):
        archive = Archive("DR-007", "west", "gzip")
        archive.commit(1, [b"red", b"red", b"blue"])
        archive.commit(2, [b"red", b"green", b"blue"])
        self.assertEqual(3, len(archive.objects))
        self.assertEqual([b"blue", b"red", b"blue"], archive.fetch("west", 1, [3, 2, 3]))
        self.assertEqual([b"red", b"green", b"blue"], archive.fetch("west", 2))
        with self.assertRaises(PermissionError):
            archive.fetch("east", 2)
        archive.revoke()
        with self.assertRaises(PermissionError):
            archive.fetch("west", 2)

    def test_missing_or_damaged_page_never_returns_partial_result(self):
        archive = Archive("DR-007", "west", "plain")
        with self.assertRaises(ValueError):
            archive.commit(1, iter([b"unexpected"]))
        archive.commit(1, [b"good", b"broken"])
        for bad in ([0], [True], [1, 3], [-1]):
            with self.assertRaises(ValueError):
                archive.fetch("west", 1, bad)
        with self.assertRaises(ValueError):
            archive.commit(1, [b"old"])
        with self.assertRaises(ValueError):
            archive.commit(3, [b"gap"])
        last = next(reversed(archive.objects))
        archive.objects[last] = b"brokEn"
        self.assertEqual([b"good"], archive.fetch("west", 1, [1]))
        with self.assertRaises(ValueError):
            archive.fetch("west", 1)

    def test_mixed_documents_repeat_exactly(self):
        old, new = render_pages(8, 1024)
        self.assertEqual((old, new), render_pages(8, 1024))
        self.assertEqual([2], [i for i in range(8) if old[i] != new[i]])
        self.assertTrue(all(len(blob) == 1024 for blob in old + new))
