#!/usr/bin/env python3
"""Update a task in tasks.json. Used by agents to report progress.

Usage:
  python3 update-task.py <task-id> --status active --progress 50
  python3 update-task.py <task-id> --stage "Build chat interface" --stage-status active
  python3 update-task.py <task-id> --status complete --progress 100
"""
import json, sys, argparse, os
from datetime import datetime, timezone

TASKS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tasks.json")

parser = argparse.ArgumentParser()
parser.add_argument("task_id")
parser.add_argument("--status", choices=["active", "complete", "pending"])
parser.add_argument("--progress", type=int)
parser.add_argument("--stage", help="Stage name to update")
parser.add_argument("--stage-status", choices=["active", "complete", "pending"])
parser.add_argument("--title", help="Update task title")
parser.add_argument("--agent", help="Update agent name")
args = parser.parse_args()

with open(TASKS_FILE) as f:
    tasks = json.loads(f.read())

task = next((t for t in tasks if t["id"] == args.task_id), None)
if not task:
    print(f"Task '{args.task_id}' not found")
    sys.exit(1)

if args.status:
    task["status"] = args.status
if args.progress is not None:
    task["progress"] = args.progress
if args.title:
    task["title"] = args.title
if args.agent:
    task["agent"] = args.agent
if args.stage and args.stage_status:
    for s in task.get("stages", []):
        if s["name"] == args.stage:
            s["status"] = args.stage_status
            break
    else:
        task.setdefault("stages", []).append({"name": args.stage, "status": args.stage_status})

task["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

with open(TASKS_FILE, "w") as f:
    f.write(json.dumps(tasks, indent=2))

print(f"✅ Updated task '{args.task_id}': status={task['status']}, progress={task['progress']}%")
