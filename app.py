import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
import threading

import av
import cv2
import pandas as pd
from pyzbar.pyzbar import decode
import streamlit as st
from streamlit_webrtc import VideoProcessorBase, WebRtcMode, webrtc_streamer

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


def send_order_email(
    to_email: str,
    supplier_name: str,
    product_name: str,
    barcode: str,
    current_stock: int,
    order_qty: int,
) -> tuple[bool, str]:
    try:
        smtp_cfg = st.secrets["smtp"]
        server = smtp_cfg["server"]
        port = int(smtp_cfg["port"])
        username = smtp_cfg["username"]
        password = smtp_cfg["password"]
        sender = smtp_cfg.get("sender", username)

        subject = f"【発注依頼】{product_name}（JAN/コード: {barcode}）"
        body = (
            f"{supplier_name} 御中\n\n"
            f"お世話になっております。在庫が規定数を下回ったため、以下の通り発注いたします。\n\n"
            f"・商品名：{product_name}\n"
            f"・バーコード：{barcode}\n"
            f"・現在庫数：{current_stock}\n"
            f"・発注数量：{order_qty}\n\n"
            f"ご確認のほど、よろしくお願いいたします。"
        )

        msg = MIMEMultipart()
        msg["From"] = sender
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))

        with smtplib.SMTP(server, port, timeout=15) as smtp:
            smtp.starttls()
            smtp.login(username, password)
            smtp.send_message(msg)

        return True, f"{supplier_name}（{to_email}）へ発注メールを送信しました。"
    except KeyError:
        return False, "Secrets の [smtp] 設定が見つかりません。設定を確認してください。"
    except Exception as e:
        return False, f"メール送信に失敗しました: {e}"


class BarcodeProcessor(VideoProcessorBase):
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.latest_code: str | None = None

    def recv(self, frame: av.VideoFrame) -> av.VideoFrame:
        img = frame.to_ndarray(format="bgr24")
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        decoded_list = decode(gray)

        if decoded_list:
            code_str = decoded_list[0].data.decode("utf-8", errors="ignore").strip()
            if code_str:
                with self.lock:
                    self.latest_code = code_str

            # 検出枠を描画
            for obj in decoded_list:
                pts = obj.polygon
                if len(pts) == 4:
                    import numpy as np

                    hull = np.array([[p.x, p.y] for p in pts], dtype=np.int32)
                    cv2.polylines(img, [hull], isClosed=True, color=(0, 200, 0), thickness=3)

        return av.VideoFrame.from_ndarray(img, format="bgr24")


if "inventory_df" not in st.session_state:
    st.session_state.inventory_df = load_inventory()
if "selected_barcode" not in st.session_state:
    st.session_state.selected_barcode = ""

df = st.session_state.inventory_df

col_left, col_right = st.columns([1.1, 1.3], gap="large")

with col_left:
    st.subheader("1. バーコード読み取り")

    webrtc_ctx = webrtc_streamer(
        key="barcode-scanner",
        mode=WebRtcMode.SENDRECV,
        video_processor_factory=BarcodeProcessor,
        media_stream_constraints={"video": {"facingMode": "environment"}, "audio": False},
        async_processing=True,
    )

    if webrtc_ctx.video_processor:
        with webrtc_ctx.video_processor.lock:
            detected = webrtc_ctx.video_processor.latest_code
        if detected:
            st.success(f"カメラ検出コード: `{detected}`")
            if st.button("このコードを対象にセット"):
                st.session_state.selected_barcode = detected
                st.rerun()

    st.markdown("---")
    manual_code = st.text_input(
        "バーコード手入力 / バーコードリーダー入力",
        value=st.session_state.selected_barcode,
        placeholder="例: 4901234567890",
    )
    if manual_code != st.session_state.selected_barcode:
        st.session_state.selected_barcode = manual_code.strip()

with col_right:
    st.subheader("2. 在庫確認・出庫/入庫・発注")
    target_code = st.session_state.selected_barcode.strip()

    if not target_code:
        st.info("左側からバーコードを読み取るか、コードを入力してください。")
    else:
        matched_idx = df.index[df["barcode"] == target_code].tolist()

        if not matched_idx:
            st.warning(f"バーコード `{target_code}` は在庫マスタに未登録です。")
            with st.form("register_new_product"):
                st.markdown("**新規商品として登録**")
                p_name = st.text_input("商品名")
                p_stock = st.number_input("初期在庫数", min_value=0, value=10, step=1)
                p_reorder = st.number_input("発注点（この数以下で発注対象）", min_value=0, value=5, step=1)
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

            st.caption(f"発注先: {row['supplier_name']} <{row['supplier_email']}> / 標準発注数: {row['order_qty']} 個")

            c_out, c_in = st.columns(2)
            with c_out:
                if st.button("在庫を1個減らす（出庫）", use_container_width=True):
                    st.session_state.inventory_df.loc[idx, "stock"] = max(0, int(row["stock"]) - 1)
                    save_inventory(st.session_state.inventory_df)
                    st.rerun()
            with c_in:
                if st.button("在庫を1個増やす（入庫）", use_container_width=True):
                    st.session_state.inventory_df.loc[idx, "stock"] = int(row["stock"]) + 1
                    save_inventory(st.session_state.inventory_df)
                    st.rerun()

            updated_row = st.session_state.inventory_df.loc[idx]
            current_stock = int(updated_row["stock"])
            reorder_point = int(updated_row["reorder_point"])

            st.markdown("---")
            if current_stock <= reorder_point:
                st.error(
                    f"在庫が発注点（{reorder_point}個）以下です（現在: {current_stock}個）。発注が必要です。"
                )
                order_qty_input = st.number_input(
                    "今回の発注数",
                    min_value=1,
                    value=int(updated_row["order_qty"]),
                    step=1,
                )
                if st.button("発注先にメールを送信", type="primary"):
                    ok, msg = send_order_email(
                        to_email=str(updated_row["supplier_email"]),
                        supplier_name=str(updated_row["supplier_name"]),
                        product_name=str(updated_row["product_name"]),
                        barcode=str(updated_row["barcode"]),
                        current_stock=current_stock,
                        order_qty=int(order_qty_input),
                    )
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
            else:
                st.success(f"在庫は十分です（現在: {current_stock}個 / 発注点: {reorder_point}個以下）。")

st.markdown("---")
st.subheader("3. 在庫一覧")
st.dataframe(st.session_state.inventory_df, use_container_width=True, hide_index=True)
