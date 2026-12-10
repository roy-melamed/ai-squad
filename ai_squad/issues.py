"""Optional read-only intake. External issues never grant scope approval."""
import base64
import json
import os
import re
import subprocess
from urllib.request import Request, build_opener
from uuid import UUID

from .models import NoRedirect


def description(node):
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return node.get("text", "")
    sep = "" if node.get("type") == "paragraph" else "\n"
    return sep.join(description(child) for child in node.get("content", []))


def issue(source, reference):
    if source == "github":
        match = re.fullmatch(r"([a-zA-Z0-9][\w.-]*/[a-zA-Z0-9_.-]+)#([1-9][0-9]*)", reference)
        if not match:
            raise ValueError("use owner/repo#123")
        repo, number = match.groups()
        data = json.loads(subprocess.check_output(
            ["gh", "issue", "view", number, "--repo", repo, "--json", "title,body,state"],
            timeout=30, stderr=subprocess.DEVNULL))
        if data["state"] != "OPEN":
            raise ValueError("choose an open issue")
        return f"{reference}\n{data['title']}\n{data['body'] or ''}".strip()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*-[1-9][0-9]*", reference):
        raise ValueError("use a Jira issue key such as PROJECT-7")
    cloud = UUID(os.environ["JIRA_CLOUD_ID"])
    auth = os.environ["JIRA_EMAIL"] + ":" + os.environ["JIRA_API_TOKEN"]
    header = "Basic " + base64.b64encode(auth.encode()).decode()
    url = (f"https://api.atlassian.com/ex/jira/{cloud}/rest/api/3/issue/{reference}"
           "?fields=summary,description,resolution")
    req = Request(url, headers={"Authorization": header, "Accept": "application/json"})
    with build_opener(NoRedirect).open(req, timeout=30) as response:
        data = json.load(response)
    fields = data["fields"]
    if data["key"] != reference or fields["resolution"] is not None:
        raise ValueError("choose a current, unresolved issue key")
    return f"{reference}\n{fields['summary']}\n{description(fields.get('description'))}".strip()
