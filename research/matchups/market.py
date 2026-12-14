"""Check the complete role-based specification at the existing one-cent lines."""

from research.feedback.market import compare

from .state import HERE, ROOT, save

if __name__ == "__main__":
    save("market", compare(HERE, ROOT, "full", "matchup"))
