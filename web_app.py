from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from sheet_ai_analyzer import (
    parse_sheet_url,
    download_csv_from_google_sheet,
    parse_csv_text,
    summarize_metrics,
    build_basic_report,
    ask_openai_analysis,
    ask_gemini_analysis,
)
import os


app = Flask(__name__)
CORS(app)


@app.route("/", methods=["GET"])
def home():
    return send_from_directory(app.root_path, "index.html")


@app.route("/healthz", methods=["GET"])
def healthz():
    return jsonify({"ok": True})


@app.route("/analyze", methods=["POST"])
def analyze():
    data = request.json or {}
    url = data.get("url")
    provider = data.get("provider", "gemini")
    model = data.get("model", "gemini-2.5-flash")
    max_retries = int(data.get("max_retries", 3))

    if not url:
        return jsonify({"error": "url이 필요합니다."}), 400

    try:
        sheet_id, gid = parse_sheet_url(url)
        csv_text = download_csv_from_google_sheet(sheet_id, gid)
        rows = parse_csv_text(csv_text)
        if not rows:
            return jsonify({"error": "시트에서 읽은 데이터가 없습니다."}), 400

        summary = summarize_metrics(rows)
        report = build_basic_report(summary)

        ai_text = ""
        if provider == "none":
            ai_text = "AI 제공자 none 설정으로 심화 분석을 건너뜀"
        elif provider == "openai":
            key = os.environ.get("OPENAI_API_KEY")
            if not key:
                return jsonify({"error": "OPENAI_API_KEY 환경변수가 없습니다."}), 400
            ai_text = ask_openai_analysis(key, rows, summary, model=model, max_retries=max_retries)
        elif provider == "gemini":
            key = os.environ.get("GEMINI_API_KEY")
            if not key:
                return jsonify({"error": "GEMINI_API_KEY 환경변수가 없습니다."}), 400
            ai_text = ask_gemini_analysis(key, rows, summary, model=model, max_retries=max_retries)

        full_report = report + "\n\n## AI 심화 분석\n\n" + ai_text
        return jsonify(
            {
                "report": full_report,
                "summary": {
                    "rows": summary.get("rows"),
                    "total_impressions": summary.get("total_impressions"),
                    "total_clicks": summary.get("total_clicks"),
                    "total_cost": summary.get("total_cost"),
                    "total_conv": summary.get("total_conv"),
                    "total_revenue": summary.get("total_revenue"),
                    "ctr": summary.get("ctr"),
                    "cvr": summary.get("cvr"),
                    "cpc": summary.get("cpc"),
                    "cpa": summary.get("cpa"),
                    "roas": summary.get("roas"),
                    "best_roas_top3": summary.get("best_roas_top3", []),
                    "best_cpa_top3": summary.get("best_cpa_top3", []),
                },
            }
        )
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 500


if __name__ == "__main__":
    # Render/Cloud 런타임에서는 PORT 환경변수를 사용하고 0.0.0.0 바인딩이 필요
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, debug=False)

