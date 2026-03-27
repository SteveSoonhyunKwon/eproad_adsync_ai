import argparse
import csv
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime


def parse_sheet_url(url: str):
    """
    Supports URLs like:
    https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit?gid=<GID>#gid=<GID>
    """
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", url)
    if not m:
        raise ValueError("유효한 구글 스프레드시트 URL이 아닙니다.")
    sheet_id = m.group(1)

    parsed = urllib.parse.urlparse(url)
    q = urllib.parse.parse_qs(parsed.query)
    gid = None
    if "gid" in q and q["gid"]:
        gid = q["gid"][0]
    elif parsed.fragment.startswith("gid="):
        gid = parsed.fragment.replace("gid=", "")
    else:
        gid = "0"

    return sheet_id, gid


def download_csv_from_google_sheet(sheet_id: str, gid: str) -> str:
    # Public/Link-shared sheet (viewer) 기준
    tried_urls = []
    gids = [gid]
    if gid != "0":
        gids.append("0")  # 잘못된 gid 대비 fallback

    last_error = None
    for g in gids:
        export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={g}"
        tried_urls.append(export_url)
        req = urllib.request.Request(export_url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
            text = body.decode("utf-8-sig", errors="replace")
            if text.strip():
                return text
        except Exception as e:
            last_error = e

    raise RuntimeError(
        "Google Sheets CSV export 접근 실패. "
        "시트가 '링크가 있는 사용자(보기)' 이상으로 공유되어 있는지, gid가 맞는지 확인하세요.\n"
        f"- 시도 URL: {', '.join(tried_urls)}\n"
        f"- 마지막 오류: {last_error}"
    )


def parse_csv_text(csv_text: str):
    """
    시트 전체 CSV에는 여러 표가 섞여 있을 수 있으므로,
    '매체/노출/클릭/광고비' 류 헤더를 자동 탐지해 가장 그럴듯한 표를 추출한다.
    """
    matrix = list(csv.reader(io.StringIO(csv_text)))
    if not matrix:
        return []

    header_keywords = {"매체", "노출", "클릭", "광고비", "가입전환수", "매출", "CTR", "CPC", "CPM", "CVR"}

    best_header_idx = None
    best_score = -1
    for i, row in enumerate(matrix):
        normalized = [c.strip() for c in row]
        score = sum(1 for c in normalized if c in header_keywords)
        if score > best_score:
            best_score = score
            best_header_idx = i

    if best_header_idx is None or best_score < 3:
        # fallback: 그냥 첫 행 헤더로 파싱
        reader = csv.DictReader(io.StringIO(csv_text))
        return [{(k or "").strip(): (v.strip() if isinstance(v, str) else v) for k, v in r.items()} for r in reader]

    header = [c.strip() for c in matrix[best_header_idx]]
    width = len(header)
    rows = []
    for raw in matrix[best_header_idx + 1 :]:
        if len(raw) < width:
            raw = raw + [""] * (width - len(raw))
        row = [c.strip() for c in raw[:width]]
        if not any(row):
            continue

        # 다음 섹션 헤더로 넘어가는 지점에서 중단
        if row[0] in {"날짜", "통합", "기간"} and any(x in row for x in ("노출", "클릭", "광고비")):
            break

        obj = {header[idx]: row[idx] for idx in range(width) if header[idx]}
        rows.append(obj)

    return rows


def _to_float(value, reject_percent: bool = False):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s or s == "-":
        return None
    if reject_percent and "%" in s:
        return None
    s = s.replace(",", "").replace("₩", "").replace("%", "")
    try:
        return float(s)
    except ValueError:
        return None


def _pick_col(row, candidates):
    for c in candidates:
        if c in row:
            return row[c]
    return None


def summarize_metrics(rows):
    impressions = []
    clicks = []
    cost = []
    conv = []
    revenue = []

    for r in rows:
        impressions.append(_to_float(_pick_col(r, ["노출", "impressions", "Impressions"]), reject_percent=True))
        clicks.append(_to_float(_pick_col(r, ["클릭", "clicks", "Clicks"]), reject_percent=True))
        cost.append(_to_float(_pick_col(r, ["광고비", "cost", "Cost", "spend", "Spend"]), reject_percent=True))
        conv.append(_to_float(_pick_col(r, ["가입전환수", "전환", "conversions", "Conversions"]), reject_percent=True))
        revenue.append(_to_float(_pick_col(r, ["매출", "revenue", "Revenue"]), reject_percent=True))

    def ssum(vals):
        return sum(v for v in vals if v is not None)

    total_impressions = ssum(impressions)
    total_clicks = ssum(clicks)
    total_cost = ssum(cost)
    total_conv = ssum(conv)
    total_revenue = ssum(revenue)

    ctr = (total_clicks / total_impressions * 100) if total_impressions else None
    cvr = (total_conv / total_clicks * 100) if total_clicks else None
    cpc = (total_cost / total_clicks) if total_clicks else None
    cpa = (total_cost / total_conv) if total_conv else None
    roas = (total_revenue / total_cost * 100) if total_cost else None

    # 매체 컬럼 후보
    channel_stats = {}
    for r in rows:
        channel = _pick_col(r, ["매체", "채널", "channel", "source", "캠페인"]) or "미분류"
        c = _to_float(_pick_col(r, ["광고비", "cost", "spend"]), reject_percent=True)
        v = _to_float(_pick_col(r, ["가입전환수", "전환", "conversions"]), reject_percent=True)
        rev = _to_float(_pick_col(r, ["매출", "revenue"]), reject_percent=True)
        channel_l = str(channel).lower()
        if "total" in channel_l or "sub total" in channel_l or "합계" in str(channel):
            continue
        if channel not in channel_stats:
            channel_stats[channel] = {"cost": 0.0, "conv": 0.0, "revenue": 0.0}
        if c is not None:
            channel_stats[channel]["cost"] += c
        if v is not None:
            channel_stats[channel]["conv"] += v
        if rev is not None:
            channel_stats[channel]["revenue"] += rev

    channel_rank = []
    for ch, m in channel_stats.items():
        ch_cpa = (m["cost"] / m["conv"]) if m["conv"] > 0 else None
        ch_roas = (m["revenue"] / m["cost"] * 100) if m["cost"] > 0 else None
        channel_rank.append(
            {
                "channel": ch,
                "cost": m["cost"],
                "conv": m["conv"],
                "revenue": m["revenue"],
                "cpa": ch_cpa,
                "roas": ch_roas,
            }
        )

    by_best_roas = sorted(
        [x for x in channel_rank if x["roas"] is not None], key=lambda x: x["roas"], reverse=True
    )
    by_low_cpa = sorted(
        [x for x in channel_rank if x["cpa"] is not None], key=lambda x: x["cpa"]
    )

    return {
        "rows": len(rows),
        "total_impressions": total_impressions,
        "total_clicks": total_clicks,
        "total_cost": total_cost,
        "total_conv": total_conv,
        "total_revenue": total_revenue,
        "ctr": ctr,
        "cvr": cvr,
        "cpc": cpc,
        "cpa": cpa,
        "roas": roas,
        "channel_rank": channel_rank,
        "best_roas_top3": by_best_roas[:3],
        "best_cpa_top3": by_low_cpa[:3],
    }


def _fmt_money(v):
    if v is None:
        return "-"
    return f"{v:,.0f}원"


def _fmt_pct(v):
    if v is None:
        return "-"
    return f"{v:.2f}%"


def build_basic_report(summary):
    lines = []
    lines.append("# 광고 데이터 1차 분석 리포트")
    lines.append("")
    lines.append(f"- 생성 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 분석 행 수: {summary['rows']}")
    lines.append("")
    lines.append("## 전체 성과")
    lines.append(f"- 총 노출: {summary['total_impressions']:,.0f}")
    lines.append(f"- 총 클릭: {summary['total_clicks']:,.0f}")
    lines.append(f"- 총 광고비: {_fmt_money(summary['total_cost'])}")
    lines.append(f"- 총 전환: {summary['total_conv']:,.0f}")
    lines.append(f"- 총 매출: {_fmt_money(summary['total_revenue'])}")
    lines.append(f"- CTR: {_fmt_pct(summary['ctr'])}")
    lines.append(f"- CVR: {_fmt_pct(summary['cvr'])}")
    lines.append(f"- CPC: {_fmt_money(summary['cpc'])}")
    lines.append(f"- CPA: {_fmt_money(summary['cpa'])}")
    lines.append(f"- ROAS: {_fmt_pct(summary['roas'])}")
    lines.append("")

    lines.append("## 효율 상위 매체 (ROAS 기준 TOP3)")
    if summary["best_roas_top3"]:
        for x in summary["best_roas_top3"]:
            lines.append(
                f"- {x['channel']}: ROAS {_fmt_pct(x['roas'])}, 비용 {_fmt_money(x['cost'])}, 전환 {x['conv']:,.0f}"
            )
    else:
        lines.append("- ROAS 계산 가능한 매체 데이터가 없습니다.")
    lines.append("")

    lines.append("## 효율 상위 매체 (CPA 기준 TOP3)")
    if summary["best_cpa_top3"]:
        for x in summary["best_cpa_top3"]:
            lines.append(
                f"- {x['channel']}: CPA {_fmt_money(x['cpa'])}, 비용 {_fmt_money(x['cost'])}, 전환 {x['conv']:,.0f}"
            )
    else:
        lines.append("- CPA 계산 가능한 매체 데이터가 없습니다.")

    return "\n".join(lines)


def ask_openai_analysis(api_key: str, rows, summary, model: str = "gpt-4.1-mini", max_retries: int = 3):
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "당신은 광고대행사 퍼포먼스 마케팅 데이터 분석가입니다. 한국어로 실행 가능한 제안 중심으로 답하세요.",
            },
            {
                "role": "user",
                "content": (
                    "아래는 광고 성과 요약 지표와 원천 데이터 일부입니다.\n"
                    "1) 핵심 인사이트 5개\n"
                    "2) 예산 재배분 제안 3개\n"
                    "3) 즉시 실행 액션 5개\n"
                    "4) 클라이언트 보고용 5문장 요약\n\n"
                    f"[요약]\n{json.dumps(summary, ensure_ascii=False)}\n\n"
                    f"[원천 데이터(최대 200행)]\n{json.dumps(rows[:200], ensure_ascii=False)}"
                ),
            },
        ],
    }

    req_data = json.dumps(payload).encode("utf-8")
    last_err = None
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=req_data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            obj = json.loads(raw)
            return obj["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            last_err = e
            # 429/5xx는 재시도
            if e.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(2 ** attempt)
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < max_retries:
                time.sleep(2 ** attempt)
                continue
            raise

    raise RuntimeError(f"AI 호출 실패: {last_err}")


def ask_gemini_analysis(api_key: str, rows, summary, model: str = "gemini-2.5-flash", max_retries: int = 3):
    prompt = (
        "당신은 광고대행사 퍼포먼스 마케팅 데이터 분석가입니다. 한국어로 실행 가능한 제안 중심으로 답하세요.\n\n"
        "아래는 광고 성과 요약 지표와 원천 데이터 일부입니다.\n"
        "1) 핵심 인사이트 5개\n"
        "2) 예산 재배분 제안 3개\n"
        "3) 즉시 실행 액션 5개\n"
        "4) 클라이언트 보고용 5문장 요약\n\n"
        f"[요약]\n{json.dumps(summary, ensure_ascii=False)}\n\n"
        f"[원천 데이터(최대 200행)]\n{json.dumps(rows[:200], ensure_ascii=False)}"
    )

    fallback_models = [model]
    if model != "gemini-2.5-flash":
        fallback_models.append("gemini-2.5-flash")
    if model != "gemini-1.5-flash-latest":
        fallback_models.append("gemini-1.5-flash-latest")
    payload = {
        "contents": [
            {
                "parts": [{"text": prompt}],
            }
        ]
    }
    req_data = json.dumps(payload).encode("utf-8")

    last_err = None
    for selected_model in fallback_models:
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{urllib.parse.quote(selected_model)}:generateContent?key={urllib.parse.quote(api_key)}"
        )
        for attempt in range(1, max_retries + 1):
            req = urllib.request.Request(
                endpoint,
                data=req_data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                obj = json.loads(raw)
                candidates = obj.get("candidates", [])
                if not candidates:
                    raise RuntimeError(f"Gemini 응답에 candidates가 없습니다: {raw[:500]}")
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                if not text:
                    raise RuntimeError(f"Gemini 응답에서 텍스트를 추출하지 못했습니다: {raw[:500]}")
                return text
            except urllib.error.HTTPError as e:
                try:
                    err_body = e.read().decode("utf-8", errors="replace")
                except Exception:
                    err_body = ""
                last_err = RuntimeError(
                    f"Gemini HTTPError {e.code} | model={selected_model} | endpoint={endpoint} | response={err_body[:800]}"
                )
                # 모델 폐기/미지원(404)이면 fallback model로 즉시 전환
                if e.code == 404:
                    break
                if e.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                    time.sleep(2 ** attempt)
                    continue
                raise last_err
            except Exception as e:
                last_err = e
                if attempt < max_retries:
                    time.sleep(2 ** attempt)
                    continue
                raise

    raise RuntimeError(f"Gemini 호출 실패: {last_err}")


def main():
    parser = argparse.ArgumentParser(
        description="구글 스프레드시트 링크 기반 광고 AI 분석기"
    )
    parser.add_argument("--url", required=True, help="Google Spreadsheet URL")
    parser.add_argument(
        "--out",
        default="analysis-report.md",
        help="출력 리포트 파일 경로 (기본: analysis-report.md)",
    )
    parser.add_argument(
        "--provider",
        choices=["openai", "gemini", "none"],
        default="openai",
        help="AI 제공자 선택 (기본: openai)",
    )
    parser.add_argument(
        "--api-key",
        default="",
        help="공용 API 키 인자 (provider별 키 미지정 시 사용)",
    )
    parser.add_argument(
        "--openai-api-key",
        default=os.environ.get("OPENAI_API_KEY", ""),
        help="OpenAI API 키 (기본: OPENAI_API_KEY 환경변수)",
    )
    parser.add_argument(
        "--gemini-api-key",
        default=os.environ.get("GEMINI_API_KEY", ""),
        help="Gemini API 키 (기본: GEMINI_API_KEY 환경변수)",
    )
    parser.add_argument(
        "--model",
        default="gpt-4.1-mini",
        help="모델명 (예: gpt-4.1-mini, gemini-2.5-flash)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="AI 호출 재시도 횟수 (기본: 3)",
    )
    args = parser.parse_args()
    if args.provider == "gemini" and args.model.startswith("gpt-"):
        args.model = "gemini-2.5-flash"

    sheet_id, gid = parse_sheet_url(args.url)
    csv_text = download_csv_from_google_sheet(sheet_id, gid)
    rows = parse_csv_text(csv_text)
    if not rows:
        raise RuntimeError("시트에서 읽은 데이터가 없습니다. 범위/권한/탭(gid)을 확인하세요.")

    summary = summarize_metrics(rows)
    report = build_basic_report(summary)

    if args.provider == "none":
        report += (
            "\n\n## AI 심화 분석\n\n"
            "- provider가 none으로 설정되어 AI 심화 분석을 건너뛰었습니다.\n"
        )
    else:
        selected_key = ""
        if args.provider == "openai":
            selected_key = args.openai_api_key or args.api_key
        elif args.provider == "gemini":
            selected_key = args.gemini_api_key or args.api_key

    if args.provider != "none" and selected_key:
        try:
            if args.provider == "openai":
                ai_part = ask_openai_analysis(
                    selected_key, rows, summary, model=args.model, max_retries=args.max_retries
                )
            else:
                ai_part = ask_gemini_analysis(
                    selected_key, rows, summary, model=args.model, max_retries=args.max_retries
                )
            report += "\n\n## AI 심화 분석\n\n" + ai_part.strip() + "\n"
        except Exception as e:
            msg = str(e)
            if "429" in msg:
                msg += " | API 한도(RPM/TPM) 또는 결제/usage 제한에 걸린 상태일 수 있습니다."
            report += (
                "\n\n## AI 심화 분석\n\n"
                f"- AI 호출 중 오류가 발생했습니다: {msg}\n"
                "- API 키/네트워크/요금제 상태를 확인한 뒤 재실행하세요.\n"
            )
    else:
        report += (
            "\n\n## AI 심화 분석\n\n"
            "- API 키가 없어 AI 심화 분석을 건너뛰었습니다.\n"
            "- OpenAI: `--openai-api-key` 또는 `OPENAI_API_KEY`\n"
            "- Gemini: `--gemini-api-key` 또는 `GEMINI_API_KEY`\n"
        )

    with open(args.out, "w", encoding="utf-8") as f:
        f.write(report)

    print(f"[완료] 리포트 생성: {args.out}")


if __name__ == "__main__":
    main()
