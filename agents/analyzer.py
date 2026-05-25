
import os, sqlite3, json
import urllib.request, urllib.error
from datetime import datetime

OPENROUTER_KEY = os.getenv("OPENROUTER_API_KEY", "")
MODEL = "anthropic/claude-haiku-4"

class AnalyzerAgent:
    def __init__(self, db_path):
        self.db_path = db_path

    def run_sync(self, limit=10):
        """Analyze pending strategies that have no AI summary"""
        conn = sqlite3.connect(self.db_path)
        pending = conn.execute(
            "SELECT id, title, raw_content FROM strategies WHERE status='pending' AND ai_summary IS NULL ORDER BY score DESC LIMIT ?",
            (limit,)
        ).fetchall()

        analyzed = 0
        for row in pending:
            sid, title, content = row
            analysis = self._analyze(title, content or "")
            if analysis:
                conn.execute(
                    """UPDATE strategies SET ai_summary=?, roi_potential=?, barrier=?, scalability=?, score=score+?
                    WHERE id=?""",
                    (analysis["summary"], analysis["roi"], analysis["barrier"],
                     analysis["scalability"], analysis["bonus_score"], sid)
                )
                analyzed += 1
        conn.commit()
        conn.close()
        print(f"✅ AnalyzerAgent: {analyzed}/{len(pending)} strategies analyzed")
        return analyzed

    async def run(self, limit=10):
        return self.run_sync(limit)

    def _analyze(self, title, content):
        if not OPENROUTER_KEY:
            return self._fallback_analysis(title)

        prompt = f"""You are a business intelligence analyst. Analyze this internet post for money-making potential.

Title: {title}
Content: {content[:500]}

Respond with ONLY valid JSON:
{{
  "summary": "2-3 sentence analysis of the business model and why it works",
  "roi": "High/Medium/Low with brief reason",
  "barrier": "Low/Medium/High - cost and skill needed to start",
  "scalability": "High/Medium/Low - can it scale with automation?",
  "bonus_score": 0-20 (integer, 20=highly automated scalable income)
}}"""

        try:
            payload = json.dumps({
                "model": "anthropic/claude-haiku-4",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 300
            }).encode()
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=payload,
                headers={
                    "Authorization": f"Bearer {OPENROUTER_KEY}",
                    "Content-Type": "application/json"
                }
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read())
                text = data["choices"][0]["message"]["content"]
                # Extract JSON from response
                import re
                match = re.search(r'{[^}]+}', text, re.DOTALL)
                if match:
                    return json.loads(match.group())
        except Exception as e:
            print(f"  Analyzer API error: {e}")
        return self._fallback_analysis(title)

    def _fallback_analysis(self, title):
        """Basic analysis without AI when no API key"""
        title_lower = title.lower()
        roi = "High" if any(x in title_lower for x in ["$10k", "$5k", "6 fig", "passive"]) else "Medium"
        barrier = "Low" if any(x in title_lower for x in ["free", "no cost", "beginner"]) else "Medium"
        scalability = "High" if any(x in title_lower for x in ["automat", "ai", "saas", "digital"]) else "Medium"
        return {
            "summary": f"Community-verified strategy: {title[:100]}. Flagged for manual review.",
            "roi": roi,
            "barrier": barrier,
            "scalability": scalability,
            "bonus_score": 5
        }
