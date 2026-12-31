"""本地合成题逐 ID 复核。串行读取 OpenAI completions 的单行 data 事件，不计速。"""
import argparse
import http.client
import json
from itertools import zip_longest
from pathlib import Path
from uuid import uuid4


def inputs(count, width):
    """生成可复用的整数 prompt。只用于核对控制流，须先确认词表范围。"""
    for i in range(count):
        yield {"case": i, "prompt": [1000 + (i * 17 + j) % 4096 for j in range(width)]}


def read_rows(path):
    rows = {}
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            key = row["case"]
            if key in rows:
                raise ValueError(f"重复 case {key}")
            rows[key] = row
    if not rows:
        raise ValueError("空清单")
    return rows


def consume(lines, row):
    for raw in lines:
        if not raw.startswith(b"data:"):
            continue
        data = raw[5:].strip()
        if row["done"]:
            raise ValueError("DONE 后仍有数据")
        if data == b"[DONE]":
            row["done"] = True
            continue
        event = json.loads(data)
        if event.get("error"):
            raise ValueError("SSE error")
        if event.get("usage") is not None:
            row["usage"] = event["usage"]
        for choice in event.get("choices", []):
            if choice["index"] != 0 or row["finish"] is not None:
                raise ValueError("非单路或结束后仍有增量")
            if choice.get("prompt_token_ids") is not None and choice["prompt_token_ids"] != row["prompt"]:
                raise ValueError("输入 ID 不符")
            row["chunks"].append(choice.get("token_ids") or [])
            row["finish"] = choice.get("finish_reason")


def token_ids(row):
    if row.get("error"):
        raise ValueError(row["error"])
    ids = [t for chunk in row["chunks"] for t in chunk]
    usage = row["usage"]
    n, m = len(row["prompt"]), row["out"]
    if not row["done"] or row["finish"] != "length":
        raise ValueError("缺 DONE 或非定长结束")
    if not ids or any(type(t) is not int or t < 0 for t in ids):
        raise ValueError("无有效输出 ID")
    if (usage.get("prompt_tokens"), usage.get("completion_tokens"),
            usage.get("total_tokens"), len(ids)) != (n, m, n + m, m):
        raise ValueError("输入、输出、总量或 ID 长度不符")
    return ids


def capture(case, port, model, out):
    row = dict(case, out=out, request_id=uuid4().hex, chunks=[], done=False,
               finish=None, usage={}, error=None)
    body = dict(model=model, prompt=row["prompt"], request_id=row["request_id"],
                max_tokens=out, n=1, ignore_eos=True, temperature=0, repetition_penalty=1.0,
                stream=True, return_token_ids=True, stream_options={"include_usage": True})
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    try:
        conn.request("POST", "/v1/completions", json.dumps(body),
                     {"Content-Type": "application/json"})
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            consume(response, row)
        token_ids(row)
    except (http.client.HTTPException, OSError, ValueError, TypeError, KeyError) as e:
        row["error"] = str(e) or type(e).__name__
    finally:
        conn.close()
    return row


def compare(plan, a, b, out):
    if plan.keys() != a.keys() or a.keys() != b.keys():
        raise ValueError("清单与两组 case 集合不一致")
    for rows in (a, b):
        if len({r["request_id"] for r in rows.values()}) != len(rows):
            raise ValueError("重复请求 ID")
    for k in plan:
        try:
            if any((r["prompt"], r["out"]) != (plan[k]["prompt"], out) for r in (a[k], b[k])):
                raise ValueError("输入或预算变更")
            x, y = token_ids(a[k]), token_ids(b[k])
            for j, (left, right) in enumerate(zip_longest(x, y)):
                if left != right:
                    yield k, f"首处分叉（从 0 计）{j}，{left} / {right}"
                    break
        except ValueError as e:
            yield k, str(e)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    make = sub.add_parser("make")
    make.add_argument("count", type=int)
    make.add_argument("width", type=int)
    for op in ["capture", "compare"]:
        cmd = sub.add_parser(op)
        cmd.add_argument("plan")
        cmd.add_argument("out", type=int)
        if op == "capture":
            cmd.add_argument("port", type=int)
            cmd.add_argument("model")
        else:
            cmd.add_argument("a")
            cmd.add_argument("b")
    args = parser.parse_args()
    if args.op == "make":
        if min(args.count, args.width) < 1:
            parser.error("条数和长度须为正")
        for row in inputs(args.count, args.width):
            print(json.dumps(row))
        return
    plan = read_rows(args.plan)
    if args.op == "capture":
        for case in plan.values():
            print(json.dumps(capture(case, args.port, args.model, args.out)), flush=True)
    else:
        problems = list(compare(plan, read_rows(args.a), read_rows(args.b), args.out))
        for key, detail in problems:
            print(key, detail)
        print("总条数", len(plan), "异常或分叉", len(problems))
        return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
