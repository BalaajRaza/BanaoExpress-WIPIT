"""
Benchmark local Ollama models on WIPIT's real requirement-extraction task.

    python backend/scripts/bench_local.py --prd C:/path/to/PRD.md --models phi4-mini:latest qwen2.5:1.5b

For each model it feeds the document through the same prompt, output schema and token cap that Pass A uses,
batch by batch, and reports: seconds per batch, tokens per second, whether the answer was valid, how many
requirements were found and how many quotes were verbatim. It also watches free RAM so you can see how close a
model gets to the limit.

Safe by design: it only talks to the local Ollama server. No database, no cloud provider, no API keys.
The memory guard from [ollama] still applies, so a model that cannot fit is skipped instead of freezing the PC.
Only models already pulled are tried; it never downloads anything.
"""
import argparse
import re
import sys
import time
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import OllamaSettings, get_settings  # noqa: E402
from app.core.ai.prompts import get_prompt, wrap_untrusted  # noqa: E402
from app.core.ai.router import DEFAULT_MAX_TOKENS, extract_json_object  # noqa: E402
from app.core.llm_client import OllamaClient, OllamaClientError, OllamaMemoryError  # noqa: E402
from app.core.understanding.contracts import ExtractionOutput  # noqa: E402
from app.core.understanding.quotes import verify_quote  # noqa: E402
from app.services.understanding_service import LOCAL_BATCH_CHARS  # noqa: E402

Section = Tuple[str, str, str]   # (id, heading, text)


def split_sections(markdown: str) -> List[Section]:
    parts, heading, buf = [], "Introduction", []
    for line in markdown.splitlines():
        m = re.match(r"^#{1,4}\s+(.*)", line)
        if m:
            if "".join(buf).strip():
                parts.append((heading, "\n".join(buf).strip()))
            heading, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        parts.append((heading, "\n".join(buf).strip()))
    return [(f"sec_{i:04d}", h, t) for i, (h, t) in enumerate(parts) if len(t) > 40]


def batches(sections: List[Section], max_chars: int):
    batch, size = [], 0
    for s in sections:
        n = len(s[2]) + 80
        if batch and size + n > max_chars:
            yield batch
            batch, size = [], 0
        batch.append(s)
        size += n
    if batch:
        yield batch


def free_gb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().available / 1024 ** 3
    except ImportError:
        return float("nan")


def run_model(model: str, sections: List[Section], max_batches: int, base: OllamaSettings, use_schema: bool):
    client = OllamaClient(base.model_copy(update={"chat_model": model}))
    prompt = get_prompt("req_extract")
    by_id = {s[0]: s for s in sections}
    rows = []
    min_free = free_gb()
    for n, batch in enumerate(batches(sections, LOCAL_BATCH_CHARS), 1):
        if n > max_batches:
            break
        body = "\n\n".join(f"[{sid}] ## {h}\n{t}" for sid, h, t in batch)
        user = prompt.render(sections=wrap_untrusted(body), retry_note="")
        ticks: List[float] = []
        t0 = time.monotonic()
        row = {"batch": n, "chars": len(body), "secs": 0.0, "tok_s": 0.0, "ok": False, "reqs": 0, "verified": 0, "note": ""}
        try:
            raw = client.generate(
                prompt=user, system=prompt.system, model=model, format_json=True, temperature=0.1, max_retries=0,
                max_tokens=DEFAULT_MAX_TOKENS["req_extract"], raise_on_truncation=True,
                json_schema=ExtractionOutput.model_json_schema() if use_schema else None,
                on_progress=lambda _n: ticks.append(time.monotonic()),
            )
            row["secs"] = time.monotonic() - t0
            row["stats"] = dict(client.last_stats)
            if len(ticks) > 1:
                row["tok_s"] = (len(ticks) - 1) / max(0.001, ticks[-1] - ticks[0])
            out = ExtractionOutput.model_validate(extract_json_object(raw))
            row["ok"], row["reqs"] = True, len(out.requirements)
            for r in out.requirements:
                sources = [f"{by_id[r.section_id][1]}\n{by_id[r.section_id][2]}"] if r.section_id in by_id else []
                sources += [f"{h}\n{t}" for _, h, t in batch]
                if any(verify_quote(r.quote, src).verification != "UNVERIFIED" for src in sources):
                    row["verified"] += 1
        except OllamaMemoryError as e:
            row["note"] = f"SKIPPED: {e}"
            rows.append(row)
            break
        except (OllamaClientError, ValueError) as e:
            row["secs"] = time.monotonic() - t0
            row["note"] = str(e)[:90]
        min_free = min(min_free, free_gb())
        rows.append(row)
    return rows, min_free


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prd", required=True, help="Markdown/text document to read")
    ap.add_argument("--models", nargs="+", default=[get_settings().ollama.chat_model])
    ap.add_argument("--max-batches", type=int, default=3, help="Batches per model (each is up to a few minutes on a laptop)")
    ap.add_argument("--no-schema", action="store_true", help="Use plain JSON mode instead of schema-constrained output")
    ap.add_argument("--ignore-ram-check", action="store_true", help="Turn the free-RAM guard off for this run")
    ap.add_argument("--num-ctx", type=int, default=None, help="Override the context window for this run")
    ap.add_argument("--num-thread", type=int, default=None, help="Override CPU threads for this run")
    args = ap.parse_args()

    base = get_settings().ollama
    if args.num_thread:
        base = base.model_copy(update={"num_thread": args.num_thread})
    if args.ignore_ram_check:
        base = base.model_copy(update={"min_free_ram_gb": 0})
    if args.num_ctx:
        base = base.model_copy(update={"num_ctx": args.num_ctx})
    sections = split_sections(Path(args.prd).read_text(encoding="utf-8", errors="replace"))
    installed = set(OllamaClient(base).list_models())
    print(f"{len(sections)} sections, batches of up to {LOCAL_BATCH_CHARS} chars, context {base.num_ctx}, "
          f"threads {base.num_thread or 'auto'}, free RAM {free_gb():.1f} GB\n")

    for model in args.models:
        if model not in installed:
            print(f"== {model}: not installed (run: ollama pull {model})\n")
            continue
        print(f"== {model}")
        rows, low = run_model(model, sections, args.max_batches, base, use_schema=not args.no_schema)
        for r in rows:
            status = "ok " if r["ok"] else "FAIL"
            print(f"  batch {r['batch']}: {status} {r['secs']:6.1f}s  {r['tok_s']:5.1f} tok/s  "
                  f"{r['reqs']:2d} reqs, {r['verified']:2d} verified  {r['note']}")
            if r.get("stats"):
                st = r["stats"]
                print(f"           load {st['load_s']}s | read {st['prompt_tokens']} prompt tokens in {st['prompt_s']}s | "
                      f"wrote {st['output_tokens']} tokens in {st['output_s']}s")
        done = [r for r in rows if r["ok"]]
        reqs = sum(r["reqs"] for r in done)
        ver = sum(r["verified"] for r in done)
        print(f"  -> {len(done)}/{len(rows)} batches valid, quote accuracy {ver}/{reqs}"
              f"{f' ({100 * ver / reqs:.0f}%)' if reqs else ''}, lowest free RAM {low:.1f} GB\n")
        # Hand the memory back before the next model is loaded.
        try:
            import httpx
            httpx.post(f"{base.base_url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=10)
        except Exception:
            pass


if __name__ == "__main__":
    main()
