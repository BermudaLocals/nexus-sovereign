
import aiohttp, asyncio, sqlite3, json, time
from datetime import datetime

PUBLIC_SOURCES = [
    # HackerNews - Who is Hiring / Show HN
    {"name": "HackerNews Ask", "url": "https://hacker-news.firebaseio.com/v0/askstories.json", "type": "hn"},
    # Reddit business subreddits (JSON API, no auth needed)
    {"name": "r/Entrepreneur", "url": "https://www.reddit.com/r/Entrepreneur/top.json?limit=25&t=week", "type": "reddit"},
    {"name": "r/SideProject", "url": "https://www.reddit.com/r/SideProject/top.json?limit=25&t=week", "type": "reddit"},
    {"name": "r/passive_income", "url": "https://www.reddit.com/r/passive_income/top.json?limit=25&t=week", "type": "reddit"},
    {"name": "r/Affiliatemarketing", "url": "https://www.reddit.com/r/Affiliatemarketing/top.json?limit=20&t=week", "type": "reddit"},
    {"name": "r/ecommerce", "url": "https://www.reddit.com/r/ecommerce/top.json?limit=20&t=week", "type": "reddit"},
    {"name": "r/AItools", "url": "https://www.reddit.com/r/AItools/top.json?limit=20&t=week", "type": "reddit"},
    {"name": "r/dropshipping", "url": "https://www.reddit.com/r/dropshipping/top.json?limit=20&t=week", "type": "reddit"},
    # ProductHunt (public RSS)
    {"name": "ProductHunt", "url": "https://www.producthunt.com/feed", "type": "rss"},
    # IndieHackers RSS
    {"name": "IndieHackers", "url": "https://www.indiehackers.com/feed.rss", "type": "rss"},
]

KEYWORDS = [
    "making money", "revenue", "passive income", "side hustle", "$1k", "$5k", "$10k",
    "automation", "ai business", "saas", "dropshipping", "affiliate", "ugc", "faceless",
    "content creator", "monetize", "sold my", "how i make", "income report",
    "launched", "first sale", "month revenue", "6 figures", "7 figures",
    "ai influencer", "digital product", "course", "newsletter", "agency"
]

def score_relevance(text):
    """Score text for money-making relevance"""
    text_lower = text.lower()
    score = sum(3 for kw in KEYWORDS if kw in text_lower)
    # Boost for specific dollar amounts
    import re
    amounts = re.findall(r$[d,]+(?:k|m)?\b'i, text_lower)
    score += len(amounts) * 5
    return min(score, 100)

class ResearchAgent:
    def __init__(self, db_path):
        self.db_path = db_path
        self.headers = {"User-Agent": "NexusSovereign/1.0 (+research-bot)"}

    async def run(self):
        conn = sqlite3.connect(self.db_path)
        run_id = conn.execute(
            "INSERT INTO agent_runs (agent_name, status) VALUES ('ResearchAgent', 'running')"
        ).lastrowid
        conn.commit()

        total_found = 0
        total_sources = 0

        async with aiohttp.ClientSession(headers=self.headers) as session:
            for source in PUBLIC_SOURCES:
                try:
                    items = await self._fetch_source(session, source)
                    for item in items:
                        score = score_relevance(item.get('title', '') + ' ' + item.get('text', ''))
                        if score >= 9:  # Only store relevant items
                            existing = conn.execute(
                                "SELECT id FROM strategies WHERE url=?", (item.get('url', ''),)
                            ).fetchone()
                            if not existing:
                                conn.execute(
                                    """INSERT INTO strategies (title, source, url, raw_content, score, status)
                                    VALUES (?, ?, ?, ?, ?, 'pending')""",
                                    (item['title'][:200], source['name'], item.get('url','')[:500],
                                     item.get('text','')[:2000], score)
                                )
                                total_found += 1
                    total_sources += 1
                    conn.commit()
                    await asyncio.sleep(1)  # Respectful rate limiting
                except Exception as e:
                    print(f"  ⚠️ {source['name']} error: {e}")

        conn.execute(
            "UPDATE agent_runs SET sources_checked=?, strategies_found=?, status='complete', finished_at=datetime('now') WHERE id=?",
            (total_sources, total_found, run_id)
        )
        conn.commit()
        conn.close()
        print(f"✅ ResearchAgent: {total_sources} sources, {total_found} strategies found")
        return total_sources

    async def _fetch_source(self, session, source):
        items = []
        async with session.get(source['url'], timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if source['type'] == 'reddit':
                data = await resp.json()
                for post in data.get('data', {}).get('children', []):
                    p = post['data']
                    items.append({
                        'title': p.get('title', ''),
                        'url': f"https://reddit.com{p.get('permalink', '')}",
                        'text': p.get('selftext', '')[:1000]
                    })
            elif source['type'] == 'hn':
                ids = (await resp.json())[:20]
                for item_id in ids[:10]:
                    async with session.get(f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json") as ir:
                        item = await ir.json()
                        if item and item.get('title'):
                            items.append({
                                'title': item.get('title', ''),
                                'url': item.get('url', f"https://news.ycombinator.com/item?id={item_id}"),
                                'text': item.get('text', '')[:500]
                            })
            elif source['type'] == 'rss':
                text = await resp.text()
                import re
                titles = re.findall(r'<title><![CDATA[(.*?)]]></title>', text)
                links = re.findall(r'<link>(https?://[^<]+)</link>', text)
                for i, title in enumerate(titles[:15]):
                    items.append({
                        'title': title,
                        'url': links[i] if i < len(links) else '',
                        'text': title
                    })
        return items
