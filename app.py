import json
import os
import re
import time
import uuid
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib import error, request


ROOT = Path(__file__).parent
STATIC_DIR = ROOT / "static"


def json_response(handler: BaseHTTPRequestHandler, payload: dict[str, Any], status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def read_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length) if length else b"{}"
    return json.loads(raw.decode("utf-8"))


def guess_content_type(path: Path) -> str:
    if path.suffix == ".html":
        return "text/html; charset=utf-8"
    if path.suffix == ".css":
        return "text/css; charset=utf-8"
    if path.suffix == ".js":
        return "application/javascript; charset=utf-8"
    if path.suffix == ".json":
        return "application/json; charset=utf-8"
    return "text/plain; charset=utf-8"


def normalize_base_url(base_url: str) -> str:
    value = (base_url or "").strip().rstrip("/")
    return value or "https://api.openai.com/v1"


def compact(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def shorten(text: str, size: int = 180) -> str:
    data = compact(text)
    if len(data) <= size:
        return data
    return data[: size - 1] + "…"


def extract_json_object(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return None
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [compact(str(item)) for item in value if compact(str(item))]
    if isinstance(value, str):
        return [compact(line) for line in value.splitlines() if compact(line)]
    return []


@dataclass
class AgentResult:
    key: str
    title: str
    objective: str
    prompt_preview: str
    output: str
    elapsed_ms: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "objective": self.objective,
            "prompt_preview": self.prompt_preview,
            "output": self.output,
            "elapsed_ms": self.elapsed_ms,
        }


class AgentOrchestrator:
    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        brief = compact(str(payload.get("brief", "")))
        product_name = compact(str(payload.get("product_name", ""))) or "未命名项目"
        target_user = compact(str(payload.get("target_user", ""))) or "泛互联网用户"
        constraints = compact(str(payload.get("constraints", ""))) or "2 周内可做出演示版"
        mode = "live" if str(payload.get("mode", "")).lower() == "live" else "mock"
        config = {
            "base_url": normalize_base_url(str(payload.get("base_url", ""))),
            "api_key": str(payload.get("api_key", "")).strip(),
            "model": compact(str(payload.get("model", ""))) or "gpt-4.1-mini",
        }

        if not brief:
            raise ValueError("请先输入项目想法或问题描述。")

        run_id = f"run_{uuid.uuid4().hex[:8]}"
        start = time.perf_counter()

        if mode == "live":
            results, artifact = self._run_live(product_name, brief, target_user, constraints, config)
        else:
            results, artifact = self._run_mock(product_name, brief, target_user, constraints)

        total_ms = max(1, int((time.perf_counter() - start) * 1000))
        return {
            "run_id": run_id,
            "mode": mode,
            "product_name": product_name,
            "brief": brief,
            "target_user": target_user,
            "constraints": constraints,
            "artifact": artifact,
            "agents": [item.to_dict() for item in results],
            "meta": {
                "total_ms": total_ms,
                "model": config["model"] if mode == "live" else "mock-engine",
                "base_url": config["base_url"] if mode == "live" else "offline",
                "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            },
        }

    def _run_mock(
        self,
        product_name: str,
        brief: str,
        target_user: str,
        constraints: str,
    ) -> tuple[list[AgentResult], dict[str, Any]]:
        planner_payload = {
            "problem": f"{target_user} 在 {brief} 这个场景里，缺少低门槛、可快速验证价值的工具。",
            "users": [target_user, "小团队负责人", "需要快速验证想法的独立开发者"],
            "mvp_features": [
                "一句话输入需求，自动生成目标、范围和验收标准",
                "多 Agent 输出 PRD、任务拆解和风险清单",
                "保留每个 Agent 的提示词摘要和产出证据",
                "支持 mock 演示与真实模型切换",
            ],
            "milestones": [
                "第 1 天完成最小可运行工作流",
                "第 3 天完成展示页和结果结构化输出",
                "第 5 天补充申请材料所需的亮点与复盘",
            ],
            "success_metrics": [
                "10 分钟内生成一份可讨论的方案",
                "评审意见至少覆盖范围、风险、指标三类问题",
                "演示时能清楚说明 Agent 编排链路",
            ],
            "risks": [
                "如果只展示文本而没有过程证据，说服力会不足",
                "真实模型输出不稳定时需要 mock 兜底",
                "项目范围过大会影响短期交付",
            ],
        }
        planner_output = json.dumps(planner_payload, ensure_ascii=False, indent=2)

        prd_lines = [
            f"项目名：{product_name}",
            "定位：一个把模糊想法快速变成可执行方案的 Agent 工作台。",
            f"核心场景：围绕“{brief}”生成 PRD、任务拆解、评审意见和路演摘要。",
            "目标用户：独立开发者、小团队负责人、需要提交 AI 成果证明的申请者。",
            "MVP 范围：输入想法、触发多 Agent、结构化展示结果、支持导出 JSON。",
            f"约束：{constraints}。",
            "验收标准：输出内容具备完整性、可讨论性、可追溯性。",
        ]
        builder_output = "\n".join(prd_lines)

        review_lines = [
            "结论：该方案适合作为“使用 Agent 或 AI 驱动构建的具体成果”申请样例。",
            "优点：能展示编排、结果、证据链，不依赖复杂部署。",
            "建议补强：准备 1 个真实场景输入案例，截图展示输入到输出全链路。",
            "建议补强：申请时强调这是一个可复用的 AI 生产力工作台，而非一次性脚本。",
            "建议补强：如果有真实模型 key，可再生成一次 live 结果作为附加证明。",
        ]
        reviewer_output = "\n".join(review_lines)

        agents = [
            AgentResult(
                key="planner",
                title="Planner Agent",
                objective="定义问题、用户、MVP 与成功指标",
                prompt_preview=shorten(f"为 {product_name} 生成结构化项目规划，主题：{brief}"),
                output=planner_output,
                elapsed_ms=420,
            ),
            AgentResult(
                key="builder",
                title="Builder Agent",
                objective="把规划转成 PRD 与执行方案",
                prompt_preview=shorten(f"基于规划结果为 {product_name} 写一页式执行方案"),
                output=builder_output,
                elapsed_ms=510,
            ),
            AgentResult(
                key="reviewer",
                title="Reviewer Agent",
                objective="从申请视角评审方案说服力并补强",
                prompt_preview=shorten(f"评审 {product_name} 是否适合作为申请材料中的 AI 成果"),
                output=reviewer_output,
                elapsed_ms=360,
            ),
        ]

        artifact = {
            "headline": f"{product_name}：面向申请材料的 Agent 成果生成器",
            "elevator_pitch": "输入一句想法，多 Agent 自动生成方案、任务、风险和路演摘要，能直接作为 AI 驱动构建的成果证明。",
            "mvp_features": planner_payload["mvp_features"],
            "deliverables": [
                "一页式 PRD",
                "任务拆解与里程碑",
                "风险与评审清单",
                "适合申请场景的路演摘要",
            ],
            "application_angle": [
                "这是一个明确使用 Agent 编排完成的产品化成果，而非单次问答截图。",
                "支持真实模型与离线演示双模式，便于稳定展示。",
                "输出包含过程证据，可证明 AI 参与了需求分析、方案生成和评审。",
            ],
            "suggested_demo_script": [
                "输入一个真实项目想法并触发运行。",
                "展示 3 个 Agent 的不同职责和输出。",
                "重点说明最终产物可直接进入讨论或立项。",
                "补一句：该工作台本身也是用 AI 驱动快速搭建的。",
            ],
        }
        return agents, artifact

    def _run_live(
        self,
        product_name: str,
        brief: str,
        target_user: str,
        constraints: str,
        config: dict[str, str],
    ) -> tuple[list[AgentResult], dict[str, Any]]:
        if not config["api_key"]:
            raise ValueError("实时模式需要提供 API Key。")

        planner_prompt = f"""
你是项目规划 Agent。请围绕下面项目生成 JSON，不要输出多余说明。
项目名：{product_name}
项目描述：{brief}
目标用户：{target_user}
约束：{constraints}

请返回 JSON，字段必须包含：
problem, users, mvp_features, milestones, success_metrics, risks
每个列表字段给出 3-5 条。
""".strip()

        planner_raw, planner_ms = self._chat(
            config=config,
            system_prompt="你擅长把模糊产品想法整理成可执行的 MVP 规划。",
            user_prompt=planner_prompt,
        )
        planner_json = extract_json_object(planner_raw) or {
            "problem": brief,
            "users": [target_user],
            "mvp_features": ["模型输出未严格命中 JSON，已保留原始结果。"],
            "milestones": ["请查看原始输出"],
            "success_metrics": ["请查看原始输出"],
            "risks": ["请查看原始输出"],
            "raw": planner_raw,
        }

        builder_prompt = f"""
你是执行方案 Agent。请基于下面规划结果，输出一份简洁但完整的一页式方案，使用纯文本：

项目名：{product_name}
项目规划：
{json.dumps(planner_json, ensure_ascii=False, indent=2)}

必须包含以下小节：
1. 项目定位
2. 目标用户
3. MVP 范围
4. 执行路径
5. 验收标准
6. 为什么适合作为 AI/Agent 成果证明
""".strip()

        builder_raw, builder_ms = self._chat(
            config=config,
            system_prompt="你擅长输出适合评审和申请场景的一页式产品方案。",
            user_prompt=builder_prompt,
        )

        reviewer_prompt = f"""
你是评审 Agent。请站在“申请 AI 额度”评审者视角，评审下面方案是否有说服力，并给出补强建议。

项目名：{product_name}
原始需求：{brief}
规划结果：
{json.dumps(planner_json, ensure_ascii=False, indent=2)}

执行方案：
{builder_raw}

请用纯文本输出，包含：
1. 评审结论
2. 最强亮点
3. 最大短板
4. 补强建议
5. 适合申请表直接粘贴的 120 字摘要
""".strip()

        reviewer_raw, reviewer_ms = self._chat(
            config=config,
            system_prompt="你是非常严格但务实的 AI 产品评审。",
            user_prompt=reviewer_prompt,
        )

        artifact = {
            "headline": f"{product_name}：AI 驱动的方案生成与评审工作台",
            "elevator_pitch": "多 Agent 协作把模糊需求压缩成结构化方案，既给结果，也保留过程证据。",
            "mvp_features": listify(planner_json.get("mvp_features")) or ["请查看 Planner Agent 输出"],
            "deliverables": [
                "结构化项目规划",
                "一页式执行方案",
                "评审意见与补强建议",
                "可直接用于申请表的摘要",
            ],
            "application_angle": [
                "完整展示 Agent 编排链路",
                "输出可直接作为申请材料附件或截图",
                "结果与过程证据同时存在",
            ],
            "suggested_demo_script": [
                "先展示输入问题，再展开 3 个 Agent 的职责",
                "切到最终结果，强调从想法到方案的自动化缩短了产出时间",
                "最后展示评审摘要，说明该成果可复用",
            ],
        }

        agents = [
            AgentResult(
                key="planner",
                title="Planner Agent",
                objective="定义问题、用户、MVP 与成功指标",
                prompt_preview=shorten(planner_prompt),
                output=planner_raw,
                elapsed_ms=planner_ms,
            ),
            AgentResult(
                key="builder",
                title="Builder Agent",
                objective="把规划转成可展示的一页式方案",
                prompt_preview=shorten(builder_prompt),
                output=builder_raw,
                elapsed_ms=builder_ms,
            ),
            AgentResult(
                key="reviewer",
                title="Reviewer Agent",
                objective="从申请评审视角找亮点与短板",
                prompt_preview=shorten(reviewer_prompt),
                output=reviewer_raw,
                elapsed_ms=reviewer_ms,
            ),
        ]
        return agents, artifact

    def _chat(self, config: dict[str, str], system_prompt: str, user_prompt: str) -> tuple[str, int]:
        endpoint = normalize_base_url(config["base_url"]) + "/chat/completions"
        payload = {
            "model": config["model"],
            "temperature": 0.4,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(
            endpoint,
            data=data,
            headers={
                "Authorization": f"Bearer {config['api_key']}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        start = time.perf_counter()
        try:
            with request.urlopen(req, timeout=90) as resp:
                raw = resp.read().decode("utf-8")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise ValueError(f"模型接口返回错误：HTTP {exc.code} {shorten(detail, 300)}") from exc
        except error.URLError as exc:
            raise ValueError(f"无法连接模型接口：{exc.reason}") from exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        try:
            parsed = json.loads(raw)
            content = parsed["choices"][0]["message"]["content"]
            if isinstance(content, list):
                text = []
                for item in content:
                    if item.get("type") == "text":
                        text.append(item.get("text", ""))
                return "\n".join(text).strip(), elapsed_ms
            return str(content).strip(), elapsed_ms
        except (KeyError, IndexError, json.JSONDecodeError) as exc:
            raise ValueError(f"模型返回内容无法解析：{shorten(raw, 300)}") from exc


ORCHESTRATOR = AgentOrchestrator()


class RequestHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/" or self.path == "/index.html":
            self._serve_file(STATIC_DIR / "index.html")
            return

        if self.path.startswith("/static/"):
            safe_path = self.path.removeprefix("/static/").replace("\\", "/")
            target = (STATIC_DIR / safe_path).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.exists():
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            self._serve_file(target)
            return

        if self.path == "/api/health":
            json_response(self, {"ok": True, "service": "mimo-agent-demo"})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        if self.path != "/api/run":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        try:
            payload = read_body(self)
            result = ORCHESTRATOR.run(payload)
            json_response(self, {"ok": True, "data": result})
        except ValueError as exc:
            json_response(self, {"ok": False, "error": str(exc)}, status=400)
        except Exception as exc:  # noqa: BLE001
            json_response(self, {"ok": False, "error": f"服务异常：{exc}"}, status=500)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _serve_file(self, path: Path) -> None:
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", guess_content_type(path))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> None:
    port = int(os.getenv("PORT", "8090"))
    server = ThreadingHTTPServer(("127.0.0.1", port), RequestHandler)
    print(f"Mimo Agent Demo running at http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
