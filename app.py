from urllib.parse import quote
import io
import streamlit as st
from PIL import Image
from pyzbar.pyzbar import decode

st.set_page_config(page_title="バーコード在庫確認・発注", page_icon="📦", layout="centered")

# サンプル在庫マスタ（実運用では Google Sheets / Supabase / CSV / DB などに置き換え）
INVENTORY_DB = {
    "4901234567890": {
        "name": "A4コピー用紙 500枚",
        "stock": 3,
        "threshold": 5,
        "order_qty": 20,
        "supplier_name": "株式会社サンプル文具",
        "supplier_email": "order@example-bungu.jp",
    },
    "4909876543210": {
        "name": "黒ボールペン 0.5mm（10本入）",
        "stock": 12,
        "threshold": 5,
        "order_qty": 15,
        "supplier_name": "株式会社サンプル文具",
        "supplier_email": "order@example-bungu.jp",
    },
    "4512345000016": {
        "name": "除菌ウェットティッシュ 詰替",
        "stock": 2,
        "threshold": 4,
        "order_qty": 10,
        "supplier_name": "九州日用品卸センター",
        "supplier_email": "supply@example-kyushu.jp",
    },
}


def read_barcodes(uploaded_file) -> list[str]:
    image = Image.open(io.BytesIO(uploaded_file.getvalue()))
    # 読み取り精度を上げるためグレースケール化
    gray = image.convert("L")
    results = decode(gray)
    codes = []
    for r in results:
        val = r.data.decode("utf-8", errors="ignore").strip()
        if val and val not in codes:
            codes.append(val)
    return codes


def build_mailto_url(to_email: str, subject: str, body: str) -> str:
    # スペースが '+' にならないよう quote を使用
    return f"mailto:{quote(to_email)}?subject={quote(subject)}&body={quote(body)}"


st.title("📦 バーコード在庫確認・発注")
st.caption("カメラで商品バーコードを撮影し、在庫が基準値以下なら発注メールを作成します。")

camera_img = st.camera_input("バーコードを撮影してください")

selected_code = None

if camera_img is not None:
    detected_codes = read_barcodes(camera_img)

    if not detected_codes:
        st.warning("バーコードを検出できませんでした。ピントを合わせ、明るさを確保して再撮影してください。")
    elif len(detected_codes) == 1:
        selected_code = detected_codes[0]
        st.success(f"読み取り成功: `{selected_code}`")
    else:
        st.info("複数のバーコードが検出されました。対象を選択してください。")
        selected_code = st.selectbox("検出されたバーコード", detected_codes)

# カメラ読み取りが難しい場合の手動入力フォールバック
with st.expander("バーコード番号を手動入力する"):
    manual_code = st.text_input("バーコード番号", placeholder="例: 4901234567890")
    if manual_code.strip():
        selected_code = manual_code.strip()

if selected_code:
    item = INVENTORY_DB.get(selected_code)

    if item is None:
        st.error(f"バーコード `{selected_code}` は在庫マスタに登録されていません。")
        st.write("登録済みサンプルコードで試す場合:")
        st.code("\n".join(INVENTORY_DB.keys()), language="text")
    else:
        st.divider()
        st.subheader(f"商品名: {item['name']}")

        col1, col2, col3 = st.columns(3)
        col1.metric("現在庫", f"{item['stock']} 個")
        col2.metric("発注基準値", f"{item['threshold']} 個以下")
        col3.metric("発注予定数", f"{item['order_qty']} 個")

        if item["stock"] <= item["threshold"]:
            st.warning("⚠️ 在庫が基準値以下です。発注が必要です。")

            default_subject = f"【発注依頼】{item['name']}（{item['order_qty']}個）"
            default_body = (
                f"{item['supplier_name']}\n"
                f"ご担当者様\n\n"
                f"いつもお世話になっております。\n"
                f"以下の通り発注いたしますので、ご手配をお願いいたします。\n\n"
                f"・バーコード: {selected_code}\n"
                f"・商品名: {item['name']}\n"
                f"・現在庫: {item['stock']} 個（基準値: {item['threshold']} 個以下）\n"
                f"・発注数: {item['order_qty']} 個\n\n"
                f"よろしくお願いいたします。"
            )

            to_email = st.text_input("発注先メールアドレス", value=item["supplier_email"])
            subject = st.text_input("メール件名", value=default_subject)
            body = st.text_area("メール本文", value=default_body, height=220)

            mailto_link = build_mailto_url(to_email, subject, body)

            # メールソフトを起動するボタン風リンク
            st.link_button("✉️ メールソフトを起動する", mailto_link, type="primary", use_container_width=True)
            st.caption("※ クリックすると端末に設定されたメールアプリ（Outlook / Mail / Gmailハンドラ等）が件名・本文入りで開きます。")
        else:
            st.success("✅ 在庫は基準値を超えています。発注は不要です。")
