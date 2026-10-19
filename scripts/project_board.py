"""일정 보드(GitHub Projects) 내보내기 · 다시 채우기.

보드는 git 저장소 바깥에 있어 clone · fork 해도 따라오지 않고, 보드 «복사»도 이슈와 그 값은 옮기지 않는다.
그래서 보드 내용을 JSON 파일로 남겨 두고, 다른 저장소 · 보드에서 같은 상태로 다시 채운다.

    # 보드 → 파일
    python scripts/project_board.py export --owner alsgur3667 --number 1 -o docs/tracking/project-export.json

    # 파일 → 보드 (이슈는 --repo 저장소에서 «제목이 같은 것»을 찾아 넣는다)
    python scripts/project_board.py restore -i docs/tracking/project-export.json \\
        --owner pjh6954 --number 5 --repo pjh6954/wanted_3_pj [--create-missing] [--dry-run]

필요: gh CLI 로그인, 토큰에 project 권한(`gh auth refresh -s project`).
옮기는 것: 사용자가 만든 필드(Status · 날짜 · 텍스트 · 숫자 · 단일 선택)와 항목별 값, 초안 항목.
옮기지 않는 것: 보기(Table · Roadmap)는 API 로 만들 수 없어 웹 화면에서 만든다. 담당자 · 라벨은 이슈 쪽 정보다.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# 보드가 기본으로 가진 필드 — 이슈 쪽 정보라 옮기지 않는다
BUILTIN_TYPES = {"TITLE", "ASSIGNEES", "LABELS", "LINKED_PULL_REQUESTS", "MILESTONE", "REPOSITORY",
                 "REVIEWERS", "TRACKS", "TRACKED_BY", "PARENT_ISSUE", "SUB_ISSUES_PROGRESS", "ISSUE_TYPE"}
SUPPORTED_TYPES = {"SINGLE_SELECT", "DATE", "TEXT", "NUMBER"}


class BoardError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류."""


# ---------- 내보내기: GraphQL 응답 → 저장 형식 (순수 함수) ----------

def normalize_export(project: dict, owner: str, number: int) -> dict:
    """보드 응답을 저장 형식으로 바꾼다.

    입력: GraphQL 의 projectV2 노드(title · fields · items), 보드 주인, 보드 번호
    출력: {"source", "fields": [{name, dataType, options?}], "items": [{type, repo?, number?, title, state?, milestone?, values}]}
    동작: 기본 필드(제목 · 담당자 등)는 빼고 사용자가 만든 필드만 남긴다. 값도 그 필드 것만 담는다."""
    fields = []
    for f in project["fields"]["nodes"]:
        if not f or f.get("dataType") not in SUPPORTED_TYPES:
            continue
        entry = {"name": f["name"], "dataType": f["dataType"]}
        if f["dataType"] == "SINGLE_SELECT":
            entry["options"] = [o["name"] for o in f.get("options", [])]
        fields.append(entry)
    keep = {f["name"] for f in fields}

    items = []
    for node in project["items"]["nodes"]:
        content = node.get("content") or {}
        values = {}
        for v in node["fieldValues"]["nodes"]:
            name = (v.get("field") or {}).get("name")
            if name not in keep:
                continue
            for key in ("name", "date", "text", "number"):   # 단일 선택 · 날짜 · 텍스트 · 숫자 값의 키
                if key in v:
                    values[name] = v[key]
                    break
        kind = content.get("__typename", "DraftIssue")
        item = {"type": kind}
        if kind in ("Issue", "PullRequest"):
            item.update(repo=content["repository"]["nameWithOwner"], number=content["number"])
        item["title"] = content.get("title", "")
        if kind in ("Issue", "PullRequest"):
            item.update(state=content.get("state"), milestone=(content.get("milestone") or {}).get("title"))
        item["values"] = values
        items.append(item)
    return {"source": {"owner": owner, "number": number, "title": project["title"]},
            "exported_at": None, "fields": fields, "items": items}


def dump(data: dict) -> str:
    """저장용 JSON 문자열. 한글을 그대로 두고 줄바꿈으로 끝낸다(사람이 diff 로 읽게)."""
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


# ---------- 다시 채우기: 계획 세우기 (순수 함수) ----------

def value_payload(field: dict, value) -> dict:
    """필드 종류에 맞는 GraphQL 값(ProjectV2FieldValue)을 만든다. 단일 선택은 이름 → 옵션 id 로 바꾼다."""
    t = field["dataType"]
    if t == "DATE":
        return {"date": value}
    if t == "TEXT":
        return {"text": value}
    if t == "NUMBER":
        return {"number": float(value)}
    if t == "SINGLE_SELECT":
        opt = field.get("options", {}).get(value)
        if not opt:
            raise BoardError(f"선택지 {value!r} 가 대상 보드에 없다")
        return {"singleSelectOptionId": opt}
    raise BoardError(f"옮길 수 없는 필드 종류: {t}")


def plan_restore(export: dict, target_fields: dict, issues_by_title: dict, on_board: set,
                 create_missing: bool = False) -> list[dict]:
    """대상 보드에 무엇을 할지 순서대로 적은 계획을 만든다(실행은 하지 않는다).

    입력: export(내보낸 파일), target_fields({필드 이름: {id, dataType, options{이름: id}}}),
          issues_by_title(대상 저장소 이슈 {제목: 노드 id}), on_board(이미 보드에 있는 이슈 노드 id),
          create_missing(대상 저장소에 없는 이슈를 새로 만들지)
    출력: 단계 목록. op 종류 — create_field · add_item · add_draft · set_value · create_issue ·
          missing_issue(못 찾음, 건너뜀) · missing_option(선택지 없음, 건너뜀)
    동작: 필드를 먼저 만들고, 이슈는 제목으로 찾는다. 이미 보드에 있으면 넣지 않고 값만 다시 맞춘다."""
    plan: list[dict] = []
    fields = dict(target_fields)
    for f in export["fields"]:
        if f["name"] not in fields:
            plan.append({"op": "create_field", "name": f["name"], "dataType": f["dataType"],
                         "options": f.get("options", [])})
            fields[f["name"]] = {"dataType": f["dataType"],
                                 "options": {o: None for o in f.get("options", [])}}   # 만든 뒤 id 가 정해진다

    for it in export["items"]:
        title = it["title"]
        if it["type"] == "DraftIssue":
            plan.append({"op": "add_draft", "title": title})
        else:
            source = f"{it['repo']}#{it['number']}"
            issue_id = issues_by_title.get(title)
            if issue_id is None:
                if not create_missing:
                    plan.append({"op": "missing_issue", "title": title, "source": source})
                    continue
                plan.append({"op": "create_issue", "title": title, "source": source,
                             "closed": it.get("state") == "CLOSED"})
            elif issue_id not in on_board:
                plan.append({"op": "add_item", "title": title})
        for name, value in it["values"].items():
            f = fields.get(name)
            if f is None:
                continue
            if f["dataType"] == "SINGLE_SELECT" and value not in f.get("options", {}):
                plan.append({"op": "missing_option", "field": name, "value": value, "title": title})
                continue
            plan.append({"op": "set_value", "title": title, "field": name, "value": value})
    return plan


# ---------- GitHub 호출 ----------

_FIELDS = "fields(first:50){nodes{... on ProjectV2FieldCommon{id name dataType} ... on ProjectV2SingleSelectField{options{id name}}}}"
_EXPORT_Q = """query($login:String!,$number:Int!,$after:String){%s(login:$login){projectV2(number:$number){
  id title %s
  items(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{ id
    content{__typename ... on Issue{id number title state repository{nameWithOwner} milestone{title}}
                       ... on PullRequest{id number title state repository{nameWithOwner} milestone{title}}
                       ... on DraftIssue{title}}
    fieldValues(first:30){nodes{__typename
      ... on ProjectV2ItemFieldSingleSelectValue{name field{... on ProjectV2FieldCommon{name}}}
      ... on ProjectV2ItemFieldDateValue{date field{... on ProjectV2FieldCommon{name}}}
      ... on ProjectV2ItemFieldTextValue{text field{... on ProjectV2FieldCommon{name}}}
      ... on ProjectV2ItemFieldNumberValue{number field{... on ProjectV2FieldCommon{name}}}}}}}}}}"""


def gql(query: str, **variables) -> dict:
    """gh api graphql 을 부른다. 변수는 -F(숫자 · 불) / -f(문자) 로 넘긴다."""
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for k, v in variables.items():
        if v is None:
            continue
        args += ["-F" if isinstance(v, (int, bool)) else "-f", f"{k}={v}"]
    run = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
    if run.returncode != 0:
        raise BoardError(run.stderr.strip() or "gh api graphql 실패")
    body = json.loads(run.stdout)
    if body.get("errors"):
        raise BoardError(body["errors"][0].get("message", "GraphQL 오류"))
    return body["data"]


def fetch_project(owner: str, number: int) -> dict:
    """보드 전체(필드 · 모든 항목)를 읽는다. 주인이 사용자 · 조직 어느 쪽이든 찾는다."""
    for kind in ("user", "organization"):
        nodes, after, head = [], None, None
        try:
            while True:
                data = gql(_EXPORT_Q % (kind, _FIELDS), login=owner, number=number, after=after)
                proj = (data.get(kind) or {}).get("projectV2")
                if proj is None:
                    break
                head = proj
                nodes += proj["items"]["nodes"]
                page = proj["items"]["pageInfo"]
                if not page["hasNextPage"]:
                    head["items"]["nodes"] = nodes
                    return head
                after = page["endCursor"]
        except BoardError:
            continue
    raise BoardError(f"보드를 찾을 수 없다: {owner} #{number}")


def target_state(project: dict) -> tuple[dict, set, dict]:
    """대상 보드의 필드 · 이미 들어 있는 이슈 · 항목 id 를 정리한다."""
    fields = {}
    for f in project["fields"]["nodes"]:
        if f and f.get("dataType") in SUPPORTED_TYPES:
            fields[f["name"]] = {"id": f["id"], "dataType": f["dataType"],
                                 "options": {o["name"]: o["id"] for o in f.get("options", [])}}
    on_board, item_of = set(), {}
    for n in project["items"]["nodes"]:
        c = n.get("content") or {}
        if c.get("id"):
            on_board.add(c["id"])
            item_of[c["id"]] = n["id"]
        elif c.get("__typename") == "DraftIssue":
            item_of[("draft", c.get("title"))] = n["id"]
    return fields, on_board, item_of


def repo_issues(repo: str) -> dict:
    """저장소의 모든 이슈 {제목: 노드 id}. 제목이 겹치면 번호가 작은 것을 쓴다."""
    owner, name = repo.split("/")
    out, after = {}, None
    q = """query($o:String!,$n:String!,$after:String){repository(owner:$o,name:$n){
      issues(first:100,after:$after,orderBy:{field:CREATED_AT,direction:ASC}){pageInfo{hasNextPage endCursor} nodes{id title}}}}"""
    while True:
        data = gql(q, o=owner, n=name, after=after)["repository"]["issues"]
        for node in data["nodes"]:
            out.setdefault(node["title"], node["id"])
        if not data["pageInfo"]["hasNextPage"]:
            return out
        after = data["pageInfo"]["endCursor"]


def cmd_export(owner: str, number: int, out: Path) -> None:
    data = normalize_export(fetch_project(owner, number), owner, number)
    data["exported_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dump(data), encoding="utf-8")
    print(f"내보냄: 필드 {len(data['fields'])}개 · 항목 {len(data['items'])}개 → {out}")


def cmd_restore(src: Path, owner: str, number: int, repo: str, create_missing: bool, dry: bool) -> None:
    export = json.loads(src.read_text(encoding="utf-8"))
    project = fetch_project(owner, number)
    pid = project["id"]
    fields, on_board, item_of = target_state(project)
    issues = repo_issues(repo)
    plan = plan_restore(export, fields, issues, on_board, create_missing)

    for step in plan:
        op = step["op"]
        label = f"{op:15} {step.get('title') or step.get('name')}" + (f" · {step['field']}={step['value']}" if op == "set_value" else "")
        if dry or op in ("missing_issue", "missing_option"):
            print(("[dry-run] " if dry else "[건너뜀] ") + label)
            continue
        if op == "create_field":
            opts = ",".join("{name:%s,color:GRAY,description:\"\"}" % json.dumps(o, ensure_ascii=False) for o in step["options"])
            extra = f",singleSelectOptions:[{opts}]" if step["dataType"] == "SINGLE_SELECT" else ""
            q = ("mutation($p:ID!,$n:String!){createProjectV2Field(input:{projectId:$p,dataType:%s,name:$n%s})"
                 "{projectV2Field{... on ProjectV2FieldCommon{id name dataType} ... on ProjectV2SingleSelectField{options{id name}}}}}") % (step["dataType"], extra)
            f = gql(q, p=pid, n=step["name"])["createProjectV2Field"]["projectV2Field"]
            fields[f["name"]] = {"id": f["id"], "dataType": f["dataType"],
                                 "options": {o["name"]: o["id"] for o in f.get("options", [])}}
        elif op == "create_issue":
            owner_r, name_r = repo.split("/")
            rid = gql("query($o:String!,$n:String!){repository(owner:$o,name:$n){id}}", o=owner_r, n=name_r)["repository"]["id"]
            body = f"보드 복원으로 만든 이슈. 원본: {step['source']}"
            iid = gql("mutation($r:ID!,$t:String!,$b:String!){createIssue(input:{repositoryId:$r,title:$t,body:$b}){issue{id}}}",
                      r=rid, t=step["title"], b=body)["createIssue"]["issue"]["id"]
            if step["closed"]:
                gql("mutation($i:ID!){closeIssue(input:{issueId:$i,stateReason:COMPLETED}){issue{id}}}", i=iid)
            issues[step["title"]] = iid
            item_of[iid] = gql("mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c}){item{id}}}",
                               p=pid, c=iid)["addProjectV2ItemById"]["item"]["id"]
        elif op == "add_item":
            iid = issues[step["title"]]
            item_of[iid] = gql("mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c}){item{id}}}",
                               p=pid, c=iid)["addProjectV2ItemById"]["item"]["id"]
        elif op == "add_draft":
            if ("draft", step["title"]) in item_of:          # 같은 제목의 초안이 이미 있으면 다시 만들지 않는다
                print("[있음] " + label)
                continue
            item_of[("draft", step["title"])] = gql(
                "mutation($p:ID!,$t:String!){addProjectV2DraftIssue(input:{projectId:$p,title:$t}){projectItem{id}}}",
                p=pid, t=step["title"])["addProjectV2DraftIssue"]["projectItem"]["id"]
        elif op == "set_value":
            key = issues.get(step["title"])
            item_id = item_of.get(key) if key else item_of.get(("draft", step["title"]))
            if not item_id:
                print(f"[건너뜀] 항목 없음: {step['title']}")
                continue
            field = fields[step["field"]]
            val = value_payload(field, step["value"])
            vq = ", ".join(f"{k}:{json.dumps(v, ensure_ascii=False)}" for k, v in val.items())
            gql("mutation($p:ID!,$i:ID!,$f:ID!){updateProjectV2ItemFieldValue(input:{projectId:$p,itemId:$i,fieldId:$f,value:{%s}}){projectV2Item{id}}}" % vq,
                p=pid, i=item_id, f=field["id"])
        print("[완료] " + label)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="일정 보드 내보내기 · 다시 채우기")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--owner", required=True); e.add_argument("--number", type=int, required=True)
    e.add_argument("-o", type=Path, default=Path("docs/tracking/project-export.json"))
    r = sub.add_parser("restore")
    r.add_argument("-i", type=Path, required=True)
    r.add_argument("--owner", required=True); r.add_argument("--number", type=int, required=True)
    r.add_argument("--repo", required=True, help="이슈를 찾을(또는 만들) 저장소 owner/name")
    r.add_argument("--create-missing", action="store_true", help="대상 저장소에 없는 이슈를 새로 만든다")
    r.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    try:
        if a.cmd == "export":
            cmd_export(a.owner, a.number, a.o)
        else:
            cmd_restore(a.i, a.owner, a.number, a.repo, a.create_missing, a.dry_run)
    except BoardError as err:
        print(f"오류: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
