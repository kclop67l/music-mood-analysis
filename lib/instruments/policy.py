"""器乐识别黑白名单策略。"""

import json
import os


def parse_names(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.replace("|", ",").split(",")
                if item.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("名单必须是逗号分隔字符串或列表")


def load_policy(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("器乐策略文件必须是 JSON 对象")
    unknown = set(data) - {"whitelist", "blacklist"}
    if unknown:
        raise ValueError("器乐策略包含未知字段：%s" % ", ".join(sorted(unknown)))
    return {
        "whitelist": parse_names(data.get("whitelist")),
        "blacklist": parse_names(data.get("blacklist")),
    }


def resolve_policy(classes, whitelist=None, blacklist=None, policy_path=None):
    """合并文件与命令行名单；CLI 非空时覆盖文件中的同类名单。"""
    policy = {"whitelist": [], "blacklist": []}
    if policy_path:
        if not os.path.isfile(policy_path):
            raise OSError("器乐策略文件不存在：%s" % policy_path)
        policy = load_policy(policy_path)
    cli_whitelist = parse_names(whitelist)
    cli_blacklist = parse_names(blacklist)
    if cli_whitelist:
        policy["whitelist"] = cli_whitelist
    if cli_blacklist:
        policy["blacklist"] = cli_blacklist
    known = set(classes)
    for name in policy["whitelist"] + policy["blacklist"]:
        if name not in known:
            raise ValueError("器乐名单包含未知类别：%s" % name)
    return policy


def is_allowed(name, policy):
    if policy.get("whitelist") and name not in policy["whitelist"]:
        return False, "whitelist"
    if name in policy.get("blacklist", []):
        return False, "blacklist"
    return True, ""


__all__ = ["parse_names", "load_policy", "resolve_policy", "is_allowed"]
