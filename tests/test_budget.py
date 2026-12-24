import unittest
from scripts.check_budget import fits

class BudgetTests(unittest.TestCase):
    def test_exact_limit(self):
        self.assertTrue(fits(3145728, 3145728))
    def test_partition_smaller(self):
        self.assertFalse(fits(200, 199))
    def test_goal_exceeded(self):
        self.assertFalse(fits(3145729, 4194304))
    def test_invalid(self):
        for size, partition in [(0, 100), (-1, 100), (1, 0)]:
            self.assertFalse(fits(size, partition))
