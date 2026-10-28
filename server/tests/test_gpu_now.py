"""server/gpu_now.py 시험.

ssh 를 부르지 않는다. 서버가 돌려준 글(nvidia-smi · cgroup · docker ps)을 어떻게 읽는지만 검사한다.
"""

import gpu_now

CID = "a" * 64
OUT = f"""0, GPU-aaa, 1303, 24564, 0
1, GPU-bbb, 9800, 24564, 37
---
GPU-aaa, 2989185, 1280
GPU-bbb, 4242, 9700
---
2989185
4242 {CID}
---
{CID} oct3-llm Up 5 minutes
{"b" * 64} oct3-host Up 22 hours
"""


def test_parse_labels_our_container_and_other_process():
    s = gpu_now.parse(OUT)
    g0, g1 = s["gpus"]
    assert (g0["i"], g0["used"], g0["total"], g0["util"]) == (0, 1303, 24564, 0)
    assert g0["apps"] == [{"pid": "2989185", "mib": 1280, "who": "다른 프로세스"}]
    assert g1["apps"] == [{"pid": "4242", "mib": 9700, "who": "oct3-llm"}]
    assert [c["name"] for c in s["ours"]] == ["oct3-llm", "oct3-host"]
    assert s["ours"][0]["status"] == "Up 5 minutes"


def test_busy_by_memory_or_utilization():
    out = "0, GPU-a, 83, 24564, 0\n1, GPU-b, 120, 24564, 12\n2, GPU-c, 300, 24564, 0\n---\n---\n---\n"
    assert [g["busy"] for g in gpu_now.parse(out)["gpus"]] == [False, True, True]


def test_parse_empty_output_does_not_fail():
    s = gpu_now.parse("")
    assert s["gpus"] == [] and s["ours"] == []


def test_remote_command_reads_only():
    for word in ("docker stop", "docker rm", "kill", " > ", "rm -"):
        assert word not in gpu_now.REMOTE
