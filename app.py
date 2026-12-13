from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image
from pyzbar.pyzbar import decode
import streamlit as st
import streamlit.components.v1 as components

DATA_PATH = Path("inventory.csv")

st.set_page_config(page_title="バーコード在庫・発注管理", layout="wide")
st.title("バーコード在庫確認・発注アプリ")


def load_inventory() -> pd.DataFrame:
    if not DATA_PATH.exists():
        df = pd.DataFrame(
            columns=[
                "barcode",
                "product_name",
                "stock",
                "reorder_point",
                "order_qty",
                "supplier_name",
                "supplier_email",
            ]
        )
        df.to_csv(DATA_PATH, index=False)
        return df
    df = pd.read_csv(DATA_PATH, dtype={"barcode": str})
    df["barcode"] = df["barcode"].str.strip()
    df["stock"] = pd.to_numeric(df["stock"], errors="coerce").fillna(0).astype(int)
    df["reorder_point"] = (
        pd.to_numeric(df["reorder_point"], errors="coerce").fillna(0).astype(int)
    )
    df["order_qty"] = (
        pd.to_numeric(df["order_qty"], errors="coerce").fillna(1).astype(int)
    )
    return df


def save_inventory(df: pd.DataFrame) -> None:
    df.to_csv(DATA_PATH, index=False)


def decode_barcode_from_image(uploaded_file) -> list[str]:
    image = Image.open(uploaded_file).convert("RGB")
    arr = np.array(image)
    decoded_list = decode(arr)
    codes: list[str] = []
    for obj in decoded_list:
        code_str = obj.data.decode("utf-8", errors="ignore").strip()
        if code_str and code_str not in codes:
            codes.append(code_str)
    return codes


def build_order_email(
    supplier_name: str,
    supplier_email: str,
    product_name: str,
    barcode: str,
    current_stock: int,
    order_qty: int,
) -> tuple[str, str]:
    subject = f"【発注依頼】{product_name}（JAN/コード: {barcode}）"
    body = (
        f"宛先: {supplier_name} <{supplier_email}>\n"
        f"件名: {subject}\n"
        f"{'-' * 40}\n"
        f"{supplier_name} 御中\n\n"
        f"お世話になっております。在庫が規定数を下回ったため、以下の通り発注いたします。\n\n"
        f"・商品名：{product_name}\n"
        f"・バーコード：{barcode}\n"
        f"・現在庫数：{current_stock}\n"
        f"・発注数量：{order_qty}\n\n"
        f"ご確認のほど、よろしくお願いいたします。"
    )
    return subject, body


def render_copy_button(text_to_copy: str, button_label: str = "メール文面をコピー") -> None:
    escaped_text = (
        text_to_copy.replace("\\", "\\\\")
        .replace("`", "\\`")
        .replace("$", "\\$")
        .replace("\r\n", "\n")
        .replace("\n", "\\n")
    )
    html_code = f"""
    <div style="margin: 4px 0 12px 0;">
      <button
        id="copy-btn"
        onclick="copyOrderText()"
        style="
          background-color: #0f62fe;
          color: white;
          border: none;
          border-radius: 6px;
          padding: 8px 16px;
          font-size: 14px;
          font-weight: 600;
          cursor: pointer;
        "
      >
        {button_label}
      </button>
      <span id="copy-status" style="margin-left: 10px; font-size: 13px; color: #198754;"></span>
    </div>
    <script>
      function copyOrderText() {{
        const text = `{escaped_text}`;
        const statusEl = document.getElementById("copy-status");
        if (navigator.clipboard && window.isSecureContext) {{
          navigator.clipboard.writeText(text).then(() => {{
            statusEl.textContent = "コピーしました";
          }}).catch(() => {{
            fallbackCopy(text, statusEl);
          }});
        }} else {{
          fallbackCopy(text, statusEl);
        }}
      }}
      function fallbackCopy(text, statusEl) {{
        const textarea = document.createElement("textarea");
        textarea.value = text;
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        try {{
          document.execCommand("copy");
          statusEl.textContent = "コピーしました";
        }} catch (err) {{
          statusEl.textContent = "コピーできませんでした。テキスト欄から手動でコピーしてください。";
        }}
        document.body.removeChild(textarea);
      }}
    </script>
    """
    components.html(html_code, height=52)


if "inventory_df" not in st.session_state:
    st.session_state.inventory_df = load_inventory()
if "selected_barcode" not in st.session_state:
    st.session_state.selected_barcode = ""
if "last_photo_id" not in st.session_state:
    st.session_state.last_photo_id = None

df = st.session_state.inventory_df

col_left, col_right = st.columns([1.1, 1.3], gap="large")

with col_left:
    st.subheader("1. バーコード読み取り")

    camera_photo = st.camera_input("バーコードを撮影してください")

    if camera_photo is not None:
        photo_id = f"{camera_photo.name}_{camera_photo.size}"
        if photo_id != st.session_state.last_photo_id:
            st.session_state.last_photo_id = photo_id
            detected_codes = decode_barcode_from_image(camera_photo)
            if detected_codes:
                st.session_state.selected_barcode = detected_codes[0]
                st.success(f"バーコードを検出しました: `{detected_codes[0]}`")
                if len(detected_codes) > 1:
                    st.info(f"複数のコードが検出されました: {', '.join(detected_codes)}")
            else:
                st.warning(
                    "画像からバーコードを読み取れませんでした。ピントを合わせるか、下の欄から手入力してください。"
                )

    st.markdown("---")
    manual_code = st.text_input(
        "バーコード手入力 / バーコードリーダー入力",
        value=st.session_state.selected_barcode,
        placeholder="例: 4901234567890",
    )
    if manual_code != st.session_state.selected_barcode:
        st.session_state.selected_barcode = manual_code.strip()

with col_right:
    st.subheader("2. 在庫確認・出庫/入庫・発注文面")
    target_code = st.session_state.selected_barcode.strip()

    if not target_code:
        st.info("左側からバーコードを撮影するか、コードを入力してください。")
    else:
        matched_idx = df.index[df["barcode"] == target_code].tolist()

        if not matched_idx:
            st.warning(f"バーコード `{target_code}` は在庫マスタに未登録です。")
            with st.form("register_new_product"):
                st.markdown("**新規商品として登録**")
                p_name = st.text_input("商品名")
                p_stock = st.number_input("初期在庫数", min_value=0, value=10, step=1)
                p_reorder = st.number_input(
                    "発注点（この数以下で発注対象）", min_value=0, value=5, step=1
                )
                p_order_qty = st.number_input("標準発注数", min_value=1, value=20, step=1)
                p_sup_name = st.text_input("発注先名")
                p_sup_email = st.text_input("発注先メールアドレス")
                submitted = st.form_submit_button("商品を登録")

                if submitted:
                    if not p_name or not p_sup_email:
                        st.error("商品名と発注先メールアドレスは必須です。")
                    else:
                        new_row = {
                            "barcode": target_code,
                            "product_name": p_name.strip(),
                            "stock": int(p_stock),
                            "reorder_point": int(p_reorder),
                            "order_qty": int(p_order_qty),
                            "supplier_name": p_sup_name.strip(),
                            "supplier_email": p_sup_email.strip(),
                        }
                        st.session_state.inventory_df = pd.concat(
                            [df, pd.DataFrame([new_row])], ignore_index=True
                        )
                        save_inventory(st.session_state.inventory_df)
                        st.success("商品を登録しました。")
                        st.rerun()
        else:
            idx = matched_idx[0]
            row = df.loc[idx]

            m1, m2, m3 = st.columns(3)
            m1.metric("商品名", row["product_name"])
            m2.metric("現在庫", f"{row['stock']} 個")
            m3.metric("発注点", f"{row['reorder_point']} 個以下")

            st.caption(
                f"発注先: {row['supplier_name']} <{row['supplier_email']}> / 標準発注数: {row['order_qty']} 個"
            )

            c_out, c_in = st.columns(2)
            with c_out:
                if st.button("在庫を1個減らす（出庫）", use_container_width=True):
                    st.session_state.inventory_df.loc[idx, "stock"] = max(
                        0, int(row["stock"]) - 1
                    )
                    save_inventory(st.session_state.inventory_df)
                    st.rerun()
            with c_in:
                if st.button("在庫を1個増やす（入庫）", use_container_width=True):
                    st.session_state.inventory_df.loc[idx, "stock"] = (
                        int(row["stock"]) + 1
                    )
                    save_inventory(st.session_state.inventory_df)
                    st.rerun()

            updated_row = st.session_state.inventory_df.loc[idx]
            current_stock = int(updated_row["stock"])
            reorder_point = int(updated_row["reorder_point"])

            st.markdown("---")
            if current_stock <= reorder_point:
                st.error(
                    f"在庫が発注点（{reorder_point}個）以下です（現在: {current_stock}個）。発注文面を確認してください。"
                )
                order_qty_input = st.number_input(
                    "今回の発注数",
                    min_value=1,
                    value=int(updated_row["order_qty"]),
                    step=1,
                )
                _, order_body = build_order_email(
                    supplier_name=str(updated_row["supplier_name"]),
                    supplier_email=str(updated_row["supplier_email"]),
                    product_name=str(updated_row["product_name"]),
                    barcode=str(updated_row["barcode"]),
                    current_stock=current_stock,
                    order_qty=int(order_qty_input),
                )
                render_copy_button(order_body)
                st.code(order_body, language=None)
            else:
                st.success(
                    f"在庫は十分です（現在: {current_stock}個 / 発注点: {reorder_point}個以下）。"
                )

st.markdown("---")
st.subheader("3. 在庫一覧")
st.dataframe(st.session_state.inventory_df, use_container_width=True, hide_index=True)
