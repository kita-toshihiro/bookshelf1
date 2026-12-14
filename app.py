import json
import os
import urllib.parse
from typing import Any, Dict

from PIL import Image
from pyzbar.pyzbar import decode
import streamlit as st

DATA_FILE = "inventory_data.json"


def load_inventory() -> Dict[str, Dict[str, Any]]:
    """在庫データをJSONから読み込む（未作成時はサンプルデータを返す）"""
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

    default_data = {
        "4901234567890": {
            "name": "サンプル商品A（コピー用紙 A4）",
            "stock": 3,
            "threshold": 5,
            "order_qty": 20,
            "supplier_name": "株式会社サンプル商事",
            "supplier_email": "order@example.com",
        },
        "4909876543210": {
            "name": "サンプル商品B（トナーカートリッジ）",
            "stock": 10,
            "threshold": 3,
            "order_qty": 5,
            "supplier_name": "オフィスサプライ株式会社",
            "supplier_email": "supply@example.com",
        },
    }
    save_inventory(default_data)
    return default_data


def save_inventory(data: Dict[str, Dict[str, Any]]) -> None:
    """在庫データをJSONに保存する"""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def decode_barcode(image_file) -> str | None:
    """アップロード／撮影画像からバーコード文字列を抽出する"""
    if image_file is None:
        return None
    img = Image.open(image_file)
    results = decode(img)
    if not results:
        return None
    return results[0].data.decode("utf-8", errors="ignore").strip()


def build_mailto_url(
    to_email: str,
    supplier_name: str,
    barcode: str,
    product_name: str,
    current_stock: int,
    threshold: int,
    order_qty: int,
) -> str:
    """発注メール起動用の mailto URL を生成する"""
    subject = f"【在庫発注依頼】{product_name}（JAN/コード: {barcode}）"
    body = (
        f"{supplier_name} 御中\n\n"
        f"いつもお世話になっております。\n"
        f"下記商品の在庫が既定数以下となったため、発注をお願いいたします。\n\n"
        f"・商品名：{product_name}\n"
        f"・バーコード：{barcode}\n"
        f"・現在庫数：{current_stock}（発注点：{threshold}）\n"
        f"・発注数量：{order_qty}\n\n"
        f"ご確認のほど、よろしくお願いいたします。"
    )
    query = urllib.parse.urlencode(
        {"subject": subject, "body": body},
        quote_via=urllib.parse.quote,
    )
    return f"mailto:{urllib.parse.quote(to_email)}?{query}"


def main() -> None:
    st.set_page_config(page_title="バーコード在庫管理・発注", page_icon="📦", layout="centered")
    st.title("📦 バーコード在庫管理・発注アプリ")
    st.caption("カメラでバーコードを読み取り、在庫確認・新規登録・発注メール作成を行います。")

    if "inventory" not in st.session_state:
        st.session_state.inventory = load_inventory()

    inventory: Dict[str, Dict[str, Any]] = st.session_state.inventory

    # --- 1. バーコード読み取り ---
    st.subheader("1. バーコード読み取り")
    camera_photo = st.camera_input("商品のバーコードを撮影してください")

    detected_code: str | None = None
    if camera_photo is not None:
        detected_code = decode_barcode(camera_photo)
        if detected_code:
            st.success(f"バーコードを検出しました: `{detected_code}`")
        else:
            st.warning("バーコードを認識できませんでした。明るい場所で撮り直すか、下欄に手入力してください。")

    manual_code = st.text_input(
        "バーコード番号（自動検出されない場合やテスト用に入力）",
        value=detected_code or "",
        placeholder="例: 4901234567890",
    ).strip()

    barcode = manual_code or detected_code

    st.divider()

    # --- 2. 在庫照会 / 新規登録 / 発注 ---
    if not barcode:
        st.info("バーコードを撮影または入力すると、在庫状況が表示されます。")
    elif barcode in inventory:
        item = inventory[barcode]
        st.subheader("2. 在庫状況")

        col1, col2, col3 = st.columns(3)
        col1.metric("商品名", item["name"])
        col2.metric("現在庫数", f"{item['stock']} 個")
        col3.metric("発注点（既定数）", f"{item['threshold']} 個")

        st.write(f"**バーコード:** `{barcode}`")
        st.write(f"**発注先:** {item['supplier_name']}（`{item['supplier_email']}`）")
        st.write(f"**既定の発注数:** {item['order_qty']} 個")

        # 在庫数の手動調整（入庫・出庫テスト用）
        with st.expander("在庫数を更新する（入庫・出庫）"):
            new_stock = st.number_input(
                "新しい在庫数",
                min_value=0,
                value=int(item["stock"]),
                step=1,
                key=f"stock_input_{barcode}",
            )
            if st.button("在庫数を保存", key=f"save_stock_{barcode}"):
                item["stock"] = int(new_stock)
                save_inventory(inventory)
                st.success("在庫数を更新しました。")
                st.rerun()

        # 既定の個数（threshold）以下か判定
        if int(item["stock"]) <= int(item["threshold"]):
            st.error(
                f"⚠️ 在庫が既定数（{item['threshold']}個）以下です（現在 {item['stock']}個）。発注をご検討ください。"
            )
            mailto_url = build_mailto_url(
                to_email=item["supplier_email"],
                supplier_name=item["supplier_name"],
                barcode=barcode,
                product_name=item["name"],
                current_stock=int(item["stock"]),
                threshold=int(item["threshold"]),
                order_qty=int(item["order_qty"]),
            )
            st.markdown(
                f"""
                <a href="{mailto_url}" target="_blank" style="
                    display: inline-block;
                    padding: 0.6rem 1.2rem;
                    background-color: #FF4B4B;
                    color: white;
                    text-decoration: none;
                    border-radius: 0.5rem;
                    font-weight: bold;
                ">✉️ メールソフトを起動する（発注メール作成）</a>
                """,
                unsafe_allow_html=True,
            )
            st.caption("※ クリックすると端末に設定された既定のメールソフトが下書き状態で開きます。")
        else:
            st.success("✅ 在庫は既定数を上回っています。発注は不要です。")

    else:
        # 未登録商品の新規登録フォーム
        st.subheader("2. 未登録商品の新規登録")
        st.warning(f"バーコード `{barcode}` は未登録です。商品情報を登録してください。")

        with st.form("register_product_form", clear_on_submit=False):
            name = st.text_input("商品名 *", placeholder="例: コピー用紙 A4 500枚")
            stock = st.number_input("現在庫数 *", min_value=0, value=0, step=1)
            threshold = st.number_input("発注点（この個数以下で発注案内）*", min_value=0, value=5, step=1)
            order_qty = st.number_input("1回あたりの発注数 *", min_value=1, value=10, step=1)
            supplier_name = st.text_input("発注先名 *", placeholder="例: 株式会社〇〇商事")
            supplier_email = st.text_input("発注先メールアドレス *", placeholder="例: order@example.com")

            submitted = st.form_submit_button("新規商品を登録する")
            if submitted:
                if not name.strip() or not supplier_email.strip():
                    st.error("商品名と発注先メールアドレスは必須です。")
                else:
                    inventory[barcode] = {
                        "name": name.strip(),
                        "stock": int(stock),
                        "threshold": int(threshold),
                        "order_qty": int(order_qty),
                        "supplier_name": supplier_name.strip() or "お取引先様",
                        "supplier_email": supplier_email.strip(),
                    }
                    save_inventory(inventory)
                    st.success(f"「{name.strip()}」を登録しました。")
                    st.rerun()

    st.divider()

    # --- 3. 登録済み在庫一覧 ---
    with st.expander("登録済み商品一覧を見る"):
        if inventory:
            rows = [
                {
                    "バーコード": code,
                    "商品名": info["name"],
                    "在庫数": info["stock"],
                    "発注点": info["threshold"],
                    "発注数": info["order_qty"],
                    "発注先メール": info["supplier_email"],
                }
                for code, info in inventory.items()
            ]
            st.dataframe(rows, use_container_width=True)
        else:
            st.write("登録済み商品はありません。")


if __name__ == "__main__":
    main()
