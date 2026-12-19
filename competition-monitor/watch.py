"""Devpost public feed -> one deduplicated GitHub issue per batch."""
import json
import re
import subprocess
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TODAY = datetime.now(ZoneInfo("Asia/Shanghai")).date()
PREFIX = "AI 比赛与黑客松报名提醒"
TOPIC = re.compile(r"\b(ai|agents?|agentic|llms?|genai|machine learning|artificial intelligence|deep learning|computer vision|generative ai)\b|人工智能|机器学习|智能体", re.I)


def period(raw):
    start, end = raw.split(" - ")
    if end[0].isdigit():
        end = start[:3] + " " + end
    right = datetime.strptime(end, "%b %d, %Y").date()
    if start.isdigit():
        start = end[:3] + " " + start
    if "," not in start:
        start += ", " + str(right.year)
    left = datetime.strptime(start, "%b %d, %Y").date()
    if left > right:
        raise ValueError(raw)
    return left, right


def clean(text):
    return re.sub(r"[^\w .,:+&/（）-]", " ", text).strip()[:120]


def candidate(item, today):
    if item.get("open_state") != "open" or item.get("invite_only") is not False:
        return
    url = item["url"].split("?")[0].rstrip("/") + "/"
    if not re.fullmatch(r"https://[a-z0-9-]+\.devpost\.com/", url):
        return
    title = clean(item["title"])
    tags = " / ".join(clean(t["name"]) for t in item["themes"])
    if not TOPIC.search(title+" "+tags):
        return
    start, end = period(item["submission_period_dates"])
    age, left = (today-start).days, (end-today).days
    if not 0 <= age <= 14 or left < 7:
        return
    location = clean((item.get("displayed_location") or {}).get("location") or "待核实")
    score = 4 * ("Beginner Friendly" in tags) + 3 * (location=="Online") + 2 * ("agent" in title.lower())
    key = f"{int(item['id'])}:{end}"
    entry = (f"### [{title}]({url})\n\n"
             f"- {location} · {tags}\n"
             f"- 提交期 {start} 至 {end}，距提交结束约 {left} 天\n"
             f"- [查看规则和报名限制]({url}rules)\n\n"
             f"<!-- scout:{key} -->")
    return key, score, start, entry


def search():
    events = {}
    success = 0
    for query in ("AI", "machine learning", "LLM", "agent"):
        params = urlencode({"search":query, "status[]":"open"})
        request = Request("https://devpost.com/api/hackathons?"+params,
                          headers={"User-Agent":"OpportunityScout/0.1 (read-only)"})
        try:
            with urlopen(request, timeout=18) as response:
                items = json.load(response)["hackathons"]
            if not isinstance(items,list) or not items:
                print("No results:", query)
                continue
            for item in items:
                try:
                    row = candidate(item,TODAY)
                    if row:
                        events[row[0]] = row
                except (ValueError, TypeError, KeyError, AttributeError) as error:
                    print("Skipped invalid entry",repr(error))
            success += 1
        except (OSError, ValueError, KeyError, TypeError) as error:
            print("Source failed:",query,error)
    if not success:
        raise SystemExit("No usable Devpost feeds. No notification sent.")
    print("Feeds:",success,"Candidates:",len(events))
    return sorted(events.values(),key=lambda row:row[1:3],reverse=True)


def history(repo):
    data = subprocess.check_output([
        "gh","api","--paginate",f"repos/{repo}/issues?state=all&per_page=100",
        "--jq",'.[] | select(.user.login == "github-actions[bot]" and (.title | startswith("AI 比赛与黑客松报名提醒"))) | .body'
    ],text=True)
    return set(re.findall(r'<!-- scout:(\d+:\d{4}-\d\d-\d\d) -->',data))


def digest(rows, seen):
    fresh = [entry for key,_,_,entry in rows if key not in seen][:5]
    if not fresh:
        return ""
    return ("以下活动在 Devpost 标为开放，提交期开始不超过 14 天，距提交结束至少 7 天。\n\n"
            "**提交结束日期不等于报名截止日期。** 请先核对报名状态、时区和参赛资格，再自行报名。\n\n"
            + "\n\n".join(fresh))


def main():
    rows = search()
    if sys.argv[1:] != ["--notify"]:
        print(digest(rows,set()))
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    body = digest(rows,history(repo))
    if body:
        subprocess.run(["gh","issue","create","--repo",repo,"--title",f"{PREFIX} · {TODAY}",
                        "--assignee",repo.split("/")[0],"--body-file","-"],input=body,text=True,check=True)
    else:
        print("No new opportunities.")


if __name__ == "__main__":
    main()
