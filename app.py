import urllib.parse
import cv2
import numpy as np
from PIL import Image
from pyzbar.pyzbar import decode
import streamlit as st

st.set_page_config(page_title="バーコード在庫確認・発注", page_icon="📦")

# サンプル在庫マスタ（実運用ではCSV・Google Sheets・DB等に置き換え）
INVENTORY_DB = {
    "4901234567890": {
        "name": "高機能コピー用紙 A4 (500枚)",
        "stock": 3,
        "reorder_threshold": 5,
        "order_qty": 10,
        "supplier_name": "株式会社サンプルオフィス",
        "supplier_email": "order@example.com",
    },
    "4909876543210": {
        "name": "黒ボールペン 0.5mm (10本入)",
        "stock": 12,
        "reorder_threshold": 5,
        "order_qty": 20,
        "supplier_name": "文具サプライ株式会社",
        "supplier_email": "sales@bungu-example.com",
    },
    "4549995000001": {
        "name": "ラベルシール ノーカット (100枚)",
        "stock": 5,
        "reorder_threshold": 5,
        "order_qty": 15,
        "supplier_name": "ラベル工業有限会社",
        "supplier_email": "support@label-example.com",
    },
}


def decode_barcodes(uploaded_file) -> list[str]:
    """st.camera_input の画像からバーコード文字列を抽出する"""
    pil_img = Image.open(uploaded_file).convert("RGB")
    img_np = np.array(pil_img)

    # そのままデコード
    results = decode(img_np)

    # 読めない場合はグレースケール・コントラスト強調で再試行
    if not results:
        gray = cv2.cvtColor(img_np, cv2.COLOR_RGB2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.img_decode_prep if hasattr(clahe, "img_decode_prep") else clahe.apply(gray)
        results = decode(enhanced)

    codes = []
    for r in results:
        val = r.data.decode("utf-8", errors="ignore").strip()
        if val and val not in codes:
            codes.append(val)
    return codes


def build_mailto_url(to_email: str, subject: str, body: str) -> str:
    """mailto リンクを生成（改行は CRLF にするとメーラーで崩れにくい）"""
    normalized_body = body.replace("\r\n", "\n").replace("\n", "\r\n")
    query = urllib.parse.urlencode(
        {"subject": subject, "body": normalized_body},
        quote_via=urllib.parse.quote,
    )
    return f"mailto:{to_email}?{query}"


st.title("📦 バーコード在庫確認・発注アプリ")
st.caption("カメラで商品バーコードを読み取り、在庫が基準以下の場合に発注メールを作成します。")

camera_image = st.camera_input("バーコードを枠内に映して撮影してください")

barcode_value = ""
if camera_image is not None:
    detected = decode_barcodes(camera_image)
    if detected:
        if len(detected) == 1:
            barcode_value = detected[0]
            st.success(f"バーコードを検出しました: `{barcode_value}`")
        else:
            barcode_value = st.selectbox("複数のバーコードが検出されました。選択してください:", detected)
    else:
        st.warning("バーコードを読み取れませんでした。ピントを合わせるか、明るくして撮り直してください。")

# カメラで読めなかった場合の手入力フォールバック
manual_code = st.text_input("バーコード番号（手入力・修正用）", value=barcode_value).strip()

if manual_code:
    item = INVENTORY_DB.get(manual_code)
    if not item:
        st.error(f"JAN / バーコード `{manual_code}` は在庫マスタに登録されていません。")
    else:
        st.divider()
        st.subheader("在庫状況")

        is_low_stock = item["stock"] <= item["reorder_threshold"]

        col1, col2, col3 = st.columns(3)
        col1.metric("現在庫数", f"{item['stock']} 個")
        col2.metric("発注基準点", f"{item['reorder_threshold']} 個以下")
        col3.metric("状態", "要発注" if is_low_stock else "在庫十分")

        st.write(f"**商品名:** {item['name']}")
        st.write(f"**発注先:** {item['supplier_name']} (`{item['supplier_email']}`)")

        if is_low_stock:
            st.warning(
                f"在庫数（{item['stock']}個）が発注基準（{item['reorder_threshold']}個以下）に達しています。"
            )

            order_qty = st.number_input(
                "発注数量",
                min_value=1,
                value=int(item["order_qty"]),
                step=1,
            )

            default_subject = f"【発注依頼】{item['name']}（{order_qty}個）"
            default_body = (
                f"{item['supplier_name']}\n"
                f"ご担当者様\n\n"
                f"いつもお世話になっております。\n"
                f"下記の通り発注いたしますので、手配をお願いいたします。\n\n"
                f"・バーコード: {manual_code}\n"
                f"・商品名: {item['name']}\n"
                f"・発注数量: {order_qty} 個\n"
                f"・現在庫数: {item['stock']} 個\n\n"
                f"よろしくお願いいたします。"
            )

            subject = st.text_input("メール件名", value=default_subject)
            body = st.text_area("メール本文", value=default_body, height=220)

            mailto_url = build_mailto_url(item["supplier_email"], subject, body)

            # メールソフトを起動するボタン（リンクボタン）
            st.link_button(
                "✉️ メールソフトを起動する",
                url=mailto_url,
                type="primary",
                use_container_width=True,
            )
            st.caption("※ ボタンを押すと端末に設定されたメールアプリが開きます。開かない場合はブラウザのメール設定をご確認ください。")
        else:
            st.info("在庫は基準を上回っているため、発注は不要です。")
