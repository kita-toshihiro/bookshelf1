import os
import urllib.parse
from io import BytesIO

import pandas as pd
import streamlit as st
from PIL import Image, ImageOps
from pyzbar.pyzbar import decode
from sqlalchemy import Column, DateTime, Integer, String, create_engine, func, select
from sqlalchemy.orm import declarative_base, sessionmaker

st.set_page_config(page_title="バーコード在庫・発注管理", layout="wide")

Base = declarative_base()


class Product(Base):
    __tablename__ = "products"

    barcode = Column(String(64), primary_key=True)
    name = Column(String(200), nullable=False)
    stock_qty = Column(Integer, nullable=False, default=0)
    reorder_threshold = Column(Integer, nullable=False, default=5)
    reorder_qty = Column(Integer, nullable=False, default=10)
    supplier_email = Column(String(255), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


@st.cache_resource
def get_session_factory():
    db_url = None
    try:
        db_url = st.secrets.get("DATABASE_URL")
    except Exception:
        db_url = None

    if not db_url:
        db_url = os.environ.get("DATABASE_URL", "sqlite:///inventory_local.db")

    # SQLAlchemy 互換のスキーム調整（例: postgres:// -> postgresql://）
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, pool_pre_ping=True, connect_args=connect_args)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)


SessionLocal = get_session_factory()


def decode_barcode_from_upload(uploaded_file) -> str | None:
    if uploaded_file is None:
        return None
    image = Image.open(BytesIO(uploaded_file.getvalue()))
    image = ImageOps.exif_transpose(image)

    # そのまま、グレースケール、コントラスト強調の順で試行
    candidates = [
        image,
        image.convert("L"),
        ImageOps.autocontrast(image.convert("L")),
    ]
    for img in candidates:
        results = decode(img)
        if results:
            raw = results[0].data
            try:
                return raw.decode("utf-8").strip()
            except UnicodeDecodeError:
                return raw.decode("latin-1").strip()
    return None


def build_mailto_url(product: Product) -> str:
    subject = f"【発注依頼】{product.name}（バーコード: {product.barcode}）"
    body_lines = [
        "いつも大変お世話になっております。",
        "以下の商品について、在庫が基準以下となったため発注をお願いいたします。",
        "",
        f"・商品名: {product.name}",
        f"・バーコード: {product.barcode}",
        f"・現在庫数: {product.stock_qty}",
        f"・発注基準数: {product.reorder_threshold}",
        f"・発注希望数: {product.reorder_qty}",
        "",
        "ご確認のほど、よろしくお願いいたします。",
    ]
    body = "\r\n".join(body_lines)
    query = urllib.parse.urlencode({"subject": subject, "body": body}, quote_via=urllib.parse.quote)
    return f"mailto:{urllib.parse.quote(product.supplier_email)}?{query}"


def get_product(barcode: str) -> Product | None:
    with SessionLocal() as session:
        return session.get(Product, barcode)


def create_product(
    barcode: str,
    name: str,
    stock_qty: int,
    reorder_threshold: int,
    reorder_qty: int,
    supplier_email: str,
) -> tuple[bool, str]:
    with SessionLocal() as session:
        existing = session.get(Product, barcode)
        if existing is not None:
            return False, "このバーコードは既に登録されています。"
        item = Product(
            barcode=barcode,
            name=name.strip(),
            stock_qty=int(stock_qty),
            reorder_threshold=int(reorder_threshold),
            reorder_qty=int(reorder_qty),
            supplier_email=supplier_email.strip(),
        )
        session.add(item)
        session.commit()
        return True, "商品を新規登録しました。"


def adjust_stock(barcode: str, delta: int) -> tuple[bool, str]:
    with SessionLocal() as session:
        item = session.get(Product, barcode)
        if item is None:
            return False, "商品が見つかりません。"
        new_qty = max(0, int(item.stock_qty) + int(delta))
        item.stock_qty = new_qty
        session.commit()
        return True, f"在庫数を {new_qty} に更新しました。"


def update_product_settings(
    barcode: str,
    name: str,
    stock_qty: int,
    reorder_threshold: int,
    reorder_qty: int,
    supplier_email: str,
) -> tuple[bool, str]:
    with SessionLocal() as session:
        item = session.get(Product, barcode)
        if item is None:
            return False, "商品が見つかりません。"
        item.name = name.strip()
        item.stock_qty = int(stock_qty)
        item.reorder_threshold = int(reorder_threshold)
        item.reorder_qty = int(reorder_qty)
        item.supplier_email = supplier_email.strip()
        session.commit()
        return True, "商品情報を更新しました。"


def list_products() -> list[Product]:
    with SessionLocal() as session:
        stmt = select(Product).order_by(Product.barcode.asc())
        return list(session.scalars(stmt).all())


st.title("📦 バーコード在庫確認・発注アプリ")
st.caption("複数同時アクセスに対応するため、外部データベース（PostgreSQL / Supabase 等）の `DATABASE_URL` を `st.secrets` に設定して運用してください。")

tab_scan, tab_list = st.tabs(["📷 カメラ読取・在庫確認", "📋 商品一覧・管理"])

with tab_scan:
    col_cam, col_result = st.columns([1, 1.2], gap="large")

    with col_cam:
        st.subheader("1. バーコードを読み取る")
        photo = st.camera_input("バーコードを枠内に写して撮影してください", key="barcode_camera")

        detected_code = decode_barcode_from_upload(photo) if photo else None
        if photo and not detected_code:
            st.warning("カメラ画像からバーコードを自動認識できませんでした。下の入力欄に番号を入力してください。")

        if "active_barcode" not in st.session_state:
            st.session_state.active_barcode = ""

        if detected_code:
            st.session_state.active_barcode = detected_code
            st.success(f"読み取り成功: `{detected_code}`")

        manual_barcode = st.text_input(
            "バーコード番号（自動読取されない場合や手入力時）",
            value=st.session_state.active_barcode,
            placeholder="例: 4901234567890",
        ).strip()
        if manual_barcode != st.session_state.active_barcode:
            st.session_state.active_barcode = manual_barcode

    with col_result:
        st.subheader("2. 在庫状況・発注・新規登録")
        target_code = st.session_state.active_barcode

        if not target_code:
            st.info("左側からバーコードを撮影するか、バーコード番号を入力してください。")
        else:
            product = get_product(target_code)

            if product is not None:
                # 登録済み商品の在庫確認
                st.markdown(f"### {product.name}")
                st.caption(f"バーコード: `{product.barcode}` ｜ 発注先: `{product.supplier_email}`")

                m1, m2, m3 = st.columns(3)
                m1.metric("現在庫数", f"{product.stock_qty}")
                m2.metric("発注基準数（以下で発注）", f"{product.reorder_threshold}")
                m3.metric("推奨発注数", f"{product.reorder_qty}")

                # 在庫増減ボタン（都度DBから最新値を反映）
                b1, b2, b3 = st.columns(3)
                with b1:
                    if st.button("➖ 1個減らす（出庫）", use_container_width=True):
                        ok, msg = adjust_stock(product.barcode, -1)
                        st.toast(msg)
                        st.rerun()
                with b2:
                    if st.button("➕ 1個増やす（入庫）", use_container_width=True):
                        ok, msg = adjust_stock(product.barcode, 1)
                        st.toast(msg)
                        st.rerun()
                with b3:
                    if st.button("🔄 最新在庫を再取得", use_container_width=True):
                        st.rerun()

                st.divider()

                if product.stock_qty <= product.reorder_threshold:
                    st.error(
                        f"⚠️ 在庫が既定の個数（{product.reorder_threshold}個）以下になっています（現在: {product.stock_qty}個）。"
                    )
                    mailto_link = build_mailto_url(product)
                    st.link_button(
                        "✉️ メールソフトを起動する",
                        url=mailto_link,
                        type="primary",
                        use_container_width=True,
                    )
                    st.caption("押下すると端末に設定されたメールソフトが宛先・件名・本文入りで起動します。")
                else:
                    st.success(
                        f"✅ 在庫は十分です（現在: {product.stock_qty}個 / 発注基準: {product.reorder_threshold}個以下）。"
                    )

            else:
                # 未登録商品の新規登録フォーム
                st.warning(f"バーコード `{target_code}` は未登録です。新規登録を行ってください。")
                with st.form("register_new_product_form", clear_on_submit=False):
                    st.text_input("バーコード", value=target_code, disabled=True)
                    new_name = st.text_input("商品名 *", placeholder="例: コピー用紙 A4 500枚")
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        new_stock = st.number_input("現在庫数 *", min_value=0, step=1, value=1)
                    with c2:
                        new_threshold = st.number_input("発注基準数（以下で発注） *", min_value=0, step=1, value=3)
                    with c3:
                        new_reorder_qty = st.number_input("発注数 *", min_value=1, step=1, value=10)
                    new_supplier_email = st.text_input("発注先メールアドレス *", placeholder="order@supplier.example.com")

                    submitted = st.form_submit_button("この内容で新規登録する", type="primary", use_container_width=True)
                    if submitted:
                        if not new_name.strip() or not new_supplier_email.strip():
                            st.error("商品名と発注先メールアドレスは必須です。")
                        else:
                            ok, msg = create_product(
                                barcode=target_code,
                                name=new_name,
                                stock_qty=new_stock,
                                reorder_threshold=new_threshold,
                                reorder_qty=new_reorder_qty,
                                supplier_email=new_supplier_email,
                            )
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

with tab_list:
    st.subheader("登録済み商品一覧")
    products = list_products()
    if not products:
        st.info("まだ商品が登録されていません。「カメラ読取・在庫確認」タブからバーコードを読み取って登録してください。")
    else:
        rows = [
            {
                "バーコード": p.barcode,
                "商品名": p.name,
                "現在庫": p.stock_qty,
                "発注基準": p.reorder_threshold,
                "発注数": p.reorder_qty,
                "発注先メール": p.supplier_email,
                "要発注": "要発注" if p.stock_qty <= p.reorder_threshold else "OK",
            }
            for p in products
        ]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("既存商品の編集")
        options = {f"{p.name} ({p.barcode})": p for p in products}
        selected_label = st.selectbox("編集する商品を選択", list(options.keys()))
        target_p = options[selected_label]

        with st.form("edit_product_form"):
            edit_name = st.text_input("商品名", value=target_p.name)
            ec1, ec2, ec3 = st.columns(3)
            with ec1:
                edit_stock = st.number_input("現在庫数", min_value=0, step=1, value=int(target_p.stock_qty))
            with ec2:
                edit_threshold = st.number_input("発注基準数", min_value=0, step=1, value=int(target_p.reorder_threshold))
            with ec3:
                edit_reorder_qty = st.number_input("発注数", min_value=1, step=1, value=int(target_p.reorder_qty))
            edit_email = st.text_input("発注先メールアドレス", value=target_p.supplier_email)

            if st.form_submit_button("変更を保存する", use_container_width=True):
                if not edit_name.strip() or not edit_email.strip():
                    st.error("商品名と発注先メールアドレスは必須です。")
                else:
                    ok, msg = update_product_settings(
                        barcode=target_p.barcode,
                        name=edit_name,
                        stock_qty=edit_stock,
                        reorder_threshold=edit_threshold,
                        reorder_qty=edit_reorder_qty,
                        supplier_email=edit_email,
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
