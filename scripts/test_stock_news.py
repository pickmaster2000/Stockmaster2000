import unittest
from datetime import datetime, timedelta, timezone
from stock_news import review_headlines, screen_candidates, screen_etfs

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)
def headline(title, days=1):
    return {"title": title, "providerPublishTime": (NOW-timedelta(days=days)).timestamp(), "link":"https://example.com/news"}

class NewsTests(unittest.TestCase):
    def review(self, title, days=1):
        return review_headlines([headline(title, days)], "ACME", "Acme Inc", NOW)
    def test_material_risk(self):
        self.assertEqual(self.review("Acme cuts guidance", 20)["status"], "review")
    def test_expired(self):
        self.assertEqual(self.review("Acme cuts guidance", 31)["status"], "no_recent_headlines")
    def test_future(self):
        self.assertEqual(self.review("Acme cuts guidance", -1)["status"], "no_recent_headlines")
    def test_positive(self):
        self.assertEqual(self.review("Acme raises guidance")["sentiment"], "positive")
    def test_caution(self):
        self.assertEqual(self.review("Acme misses earnings estimates")["sentiment"], "caution")
    def test_speculation(self):
        self.assertNotEqual(self.review("Acme may cut guidance")["status"], "review")
    def test_other_issuer(self):
        self.assertNotEqual(self.review("Other company cuts guidance")["status"], "review")
    def test_disqualification(self):
        stock = {"ticker":"ACME","name":"Acme Inc","opportunity":{"label":"Potential Buying Opportunity","score":90}}
        screen_candidates([stock], lambda _: [headline("Acme cuts guidance")], NOW)
        self.assertEqual(stock["opportunity"]["label"], "Needs News Review")
        self.assertEqual(stock["opportunity"]["score"], 90)
    def test_unavailable(self):
        stock = {"ticker":"ACME","name":"Acme Inc","opportunity":{"label":"Potential Buying Opportunity","score":90}}
        def fail(_): raise OSError("offline")
        screen_candidates([stock], fail, NOW)
        self.assertEqual(stock["opportunity"]["news"]["status"], "unavailable")
    def test_etf_context(self):
        rows = [{"ticker":"VOO","category":"Broad Market","score":80}]
        screen_etfs(rows, lambda _: [headline("S&P 500 rises")], NOW)
        self.assertEqual(rows[0]["news"]["status"], "context")
        self.assertEqual(rows[0]["score"], 80)

if __name__ == "__main__":
    unittest.main()
