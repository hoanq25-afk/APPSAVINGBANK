import os
import streamlit as st
import pandas as pd
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta
from google import genai
from google.genai import types

# ==========================================
# CẤU HÌNH TRANG & GEMINI
# ==========================================
st.set_page_config(
    page_title="CPA Bank Savings Calculator",
    page_icon="🏦",
    layout="wide"
)

GEMINI_MODEL = "gemini-3.5-flash-lite"


def get_secret(name: str) -> str:
    """Lấy giá trị từ Streamlit Secrets hoặc biến môi trường."""
    try:
        return st.secrets[name]
    except Exception:
        return os.getenv(name, "")


def get_api_key() -> str:
    return get_secret("GOOGLE_API_KEY") or get_secret("GEMINI_API_KEY")


def get_ai_client():
    api_key = get_api_key().strip()
    if not api_key:
        return None
    return genai.Client(api_key=api_key)


# ==========================================
# HÀM HỖ TRỢ ĐỌC SỐ TIỀN BẰNG CHỮ (CHUẨN KẾ TOÁN VN)
# ==========================================
CHU_SO = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
HANG = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ"]


def doc_ba_so(n: int, co_hang_truoc: bool) -> str:
    tram = n // 100
    chuc = (n % 100) // 10
    don_vi = n % 10

    if tram == 0 and chuc == 0 and don_vi == 0:
        return ""

    ket_qua = []
    if tram > 0 or co_hang_truoc:
        ket_qua.append(f"{CHU_SO[tram]} trăm")

    if chuc == 0 and don_vi > 0 and (tram > 0 or co_hang_truoc):
        ket_qua.append("lẻ")
    elif chuc == 1:
        ket_qua.append("mười")
    elif chuc > 1:
        ket_qua.append(f"{CHU_SO[chuc]} mươi")

    if don_vi == 1:
        if chuc > 1:
            ket_qua.append("mốt")
        else:
            ket_qua.append("một")
    elif don_vi == 5:
        if chuc >= 1:
            ket_qua.append("lăm")
        else:
            ket_qua.append("năm")
    elif don_vi > 0:
        ket_qua.append(CHU_SO[don_vi])

    return " ".join(ket_qua)


def so_tien_bang_chu(so_tien: float) -> str:
    n = int(round(so_tien))
    if n == 0:
        return "Không đồng"
    if n < 0:
        return "Âm " + so_tien_bang_chu(-n).lower()

    nhom = []
    while n > 0:
        nhom.append(n % 1000)
        n //= 1000

    ket_qua = []
    so_nhom = len(nhom)
    for i in range(so_nhom - 1, -1, -1):
        gia_tri = nhom[i]
        if gia_tri > 0:
            co_hang_truoc = i < so_nhom - 1
            chuoi_ba_so = doc_ba_so(gia_tri, co_hang_truoc)
            ten_hang = HANG[i] if i < len(HANG) else ""
            if ten_hang:
                ket_qua.append(f"{chuoi_ba_so} {ten_hang}")
            else:
                ket_qua.append(chuoi_ba_so)

    chuoi_cuoi = " ".join(ket_qua).strip()
    return chuoi_cuoi[0].upper() + chuoi_cuoi[1:] + " đồng"


def format_vnd(amount: float) -> str:
    return f"{amount:,.0f} VNĐ"


# ==========================================
# HÀM NGHIỆP VỤ TÍNH LÃI (THÔNG TƯ 14/2017/TT-NHNN - CƠ SỞ 365 NGÀY)
# ==========================================
def tinh_lai_don(goc: float, lai_suat_nam: float, so_ngay: int) -> float:
    return goc * (lai_suat_nam / 100.0) * (so_ngay / 365.0)


def tinh_lai_co_ky_han(
    goc: float,
    ngay_gui: date,
    ngay_rut: date,
    ky_han_thang: int,
    lai_suat_ky_han: float,
    lai_suat_kkh: float,
    phuong_thuc: str,
):
    """
    Tính toán chi tiết theo từng chu kỳ tái tục (nếu ngày rút >= ngày đáo hạn)
    hoặc xử lý rút trước hạn (nếu ngày rút < ngày đáo hạn đầu tiên).
    """
    ngay_dao_han_dau = ngay_gui + relativedelta(months=ky_han_thang)
    tong_ngay_gui = (ngay_rut - ngay_gui).days

    # Trường hợp 1: Rút trước hạn ngay trong kỳ hạn đầu tiên
    if ngay_rut < ngay_dao_han_dau:
        tien_lai = tinh_lai_don(goc, lai_suat_kkh, tong_ngay_gui)
        bang_ke = [
            {
                "Chu kỳ": "Rút trước hạn (Kỳ 1)",
                "Từ ngày": ngay_gui.strftime("%d/%m/%Y"),
                "Đến ngày": ngay_rut.strftime("%d/%m/%Y"),
                "Số ngày": tong_ngay_gui,
                "Gốc tính lãi": goc,
                "Lãi suất áp dụng (%/năm)": lai_suat_kkh,
                "Tiền lãi kỳ": tien_lai,
                "Tổng cuối kỳ": goc + tien_lai,
            }
        ]
        return {
            "trang_thai": "RUT_TRUOC_HAN",
            "ngay_dao_han_dau": ngay_dao_han_dau,
            "tong_lai": tien_lai,
            "tong_nhan": goc + tien_lai,
            "so_ngay_thuc_gui": tong_ngay_gui,
            "bang_ke": pd.DataFrame(bang_ke),
        }

    # Trường hợp 2: Đúng hạn hoặc quá hạn (tự động tái tục theo chu kỳ)
    bang_ke = []
    goc_hien_tai = goc
    tong_lai = 0.0
    ngay_bd = ngay_gui
    chu_ky = 1

    while True:
        ngay_kt_ky = ngay_bd + relativedelta(months=ky_han_thang)

        if ngay_kt_ky <= ngay_rut:
            so_ngay_ky = (ngay_kt_ky - ngay_bd).days
            lai_ky = tinh_lai_don(goc_hien_tai, lai_suat_ky_han, so_ngay_ky)
            tong_lai += lai_ky

            if phuong_thuc == "Lãi kép (Tái tục gốc + lãi)":
                goc_sau_ky = goc_hien_tai + lai_ky
            else:
                goc_sau_ky = goc_hien_tai  # Lãi đơn: không nhập lãi vào gốc

            bang_ke.append(
                {
                    "Chu kỳ": f"Kỳ {chu_ky} (Đủ hạn)",
                    "Từ ngày": ngay_bd.strftime("%d/%m/%Y"),
                    "Đến ngày": ngay_kt_ky.strftime("%d/%m/%Y"),
                    "Số ngày": so_ngay_ky,
                    "Gốc tính lãi": goc_hien_tai,
                    "Lãi suất áp dụng (%/năm)": lai_suat_ky_han,
                    "Tiền lãi kỳ": lai_ky,
                    "Tổng cuối kỳ": goc_hien_tai + lai_ky,
                }
            )

            goc_hien_tai = goc_sau_ky
            ngay_bd = ngay_kt_ky
            chu_ky += 1

            if ngay_bd == ngay_rut:
                break
        else:
            # Phần ngày lẻ của chu kỳ tái tục chưa đủ hạn -> hưởng lãi không kỳ hạn
            so_ngay_le = (ngay_rut - ngay_bd).days
            if so_ngay_le > 0:
                lai_le = tinh_lai_don(goc_hien_tai, lai_suat_kkh, so_ngay_le)
                tong_lai += lai_le
                bang_ke.append(
                    {
                        "Chu kỳ": f"Kỳ {chu_ky} (Rút sớm sau tái tục)",
                        "Từ ngày": ngay_bd.strftime("%d/%m/%Y"),
                        "Đến ngày": ngay_rut.strftime("%d/%m/%Y"),
                        "Số ngày": so_ngay_le,
                        "Gốc tính lãi": goc_hien_tai,
                        "Lãi suất áp dụng (%/năm)": lai_suat_kkh,
                        "Tiền lãi kỳ": lai_le,
                        "Tổng cuối kỳ": goc_hien_tai + lai_le,
                    }
                )
            break

    trang_thai = "DUNG_HAN" if ngay_rut == ngay_dao_han_dau else "TAI_TUC"
    return {
        "trang_thai": trang_thai,
        "ngay_dao_han_dau": ngay_dao_han_dau,
        "tong_lai": tong_lai,
        "tong_nhan": goc + tong_lai,
        "so_ngay_thuc_gui": tong_ngay_gui,
        "bang_ke": pd.DataFrame(bang_ke),
    }


# ==========================================
# HÀM GỌI GEMINI API
# ==========================================
def goi_gemini_chatbot(client: genai.Client, system_prompt: str, messages: list) -> str:
    contents = [
        types.Content(
            role="user" if msg["role"] == "user" else "model",
            parts=[types.Part.from_text(text=msg["content"])],
        )
        for msg in messages
    ]

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.4,
        ),
    )
    return response.text


# ==========================================
# GIAO DIỆN NGƯỜI DÙNG
# ==========================================
st.title("🏦 Ứng dụng Tính Lãi Tiết Kiệm & Tư Vấn Tài Chính (Chuẩn CPA)")
st.caption(
    "Áp dụng cơ sở tính lãi 365 ngày/năm (Thông tư 14/2017/TT-NHNN) và quy định rút trước hạn (Thông tư 04/2022/TT-NHNN)."
)

# --- SIDEBAR: THÔNG SỐ NHẬP LIỆU ---
with st.sidebar:
    st.header("1. Thông tin sổ tiết kiệm")

    so_tien_gui = st.number_input(
        "Số tiền gửi (VNĐ) - Bằng số:",
        min_value=1_000_000,
        max_value=100_000_000_000,
        value=500_000_000,
        step=10_000_000,
        format="%d",
    )

    chuoi_bang_chu_tu_dong = so_tien_bang_chu(so_tien_gui)
    st.info(f"**Bằng chữ (tự động):** {chuoi_bang_chu_tu_dong}")

    so_tien_bang_chu_nhap = st.text_area(
        "Xác nhận số tiền bằng chữ (như trên giấy nộp tiền):",
        value=chuoi_bang_chu_tu_dong,
        height=68,
    )

    if so_tien_bang_chu_nhap.strip().lower() != chuoi_bang_chu_tu_dong.strip().lower():
        st.warning("⚠️ Lưu ý kế toán: Số tiền bằng chữ bạn nhập đang khác với số tiền bằng số!")

    st.divider()
    st.header("2. Hình thức & Lãi suất")

    loai_gui = st.radio(
        "Loại hình tiền gửi:",
        ["Tiết kiệm Có kỳ hạn", "Tiết kiệm Không kỳ hạn"],
    )

    ngay_gui = st.date_input("Ngày gửi tiền:", value=date.today())

    if loai_gui == "Tiết kiệm Có kỳ hạn":
        ky_han_thang = st.selectbox(
            "Thời hạn gửi (Tháng):",
            options=[1, 2, 3, 6, 9, 12, 18, 24, 36],
            index=5,  # Mặc định 12 tháng
        )
        ngay_dao_han_mac_dinh = ngay_gui + relativedelta(months=ky_han_thang)

        phuong_thuc_lai = st.radio(
            "Phương thức tính lãi:",
            ["Lãi đơn (Không nhập gốc)", "Lãi kép (Tái tục gốc + lãi)"],
        )

        lai_suat_ky_han = st.number_input(
            "Lãi suất có kỳ hạn (%/năm):",
            min_value=0.1,
            max_value=25.0,
            value=6.0,
            step=0.1,
            format="%.2f",
        )
    else:
        ky_han_thang = 0
        ngay_dao_han_mac_dinh = ngay_gui + timedelta(days=90)
        phuong_thuc_lai = "Lãi đơn (Không nhập gốc)"
        lai_suat_ky_han = 0.0

    lai_suat_kkh = st.number_input(
        "Lãi suất không kỳ hạn (%/năm):",
        min_value=0.0,
        max_value=5.0,
        value=0.2,
        step=0.05,
        format="%.2f",
    )

    ngay_rut = st.date_input(
        "Ngày dự kiến rút tiền:",
        value=ngay_dao_han_mac_dinh,
        min_value=ngay_gui + timedelta(days=1),
    )

    st.divider()
    st.header("3. Trợ lý AI (Gemini)")
    if get_api_key():
        st.success(f"✅ Đã kết nối `{GEMINI_MODEL}`")
    else:
        st.warning("⚠️ Chưa cấu hình `GOOGLE_API_KEY` trong Secrets/Environment.")

    if st.button("🗑️ Xóa lịch sử chat", use_container_width=True):
        st.session_state.chat_messages = []
        st.rerun()

# ==========================================
# XỬ LÝ TÍNH TOÁN CHÍNH & TẠO NGỮ CẢNH CHO AI
# ==========================================
so_ngay_thuc_gui = (ngay_rut - ngay_gui).days
ai_context_lines = [
    f"- Loại hình tiền gửi: {loai_gui}",
    f"- Số tiền gốc: {format_vnd(so_tien_gui)} ({chuoi_bang_chu_tu_dong})",
    f"- Ngày gửi: {ngay_gui.strftime('%d/%m/%Y')}",
    f"- Ngày dự kiến rút: {ngay_rut.strftime('%d/%m/%Y')} ({so_ngay_thuc_gui} ngày thực gửi)",
    f"- Lãi suất không kỳ hạn: {lai_suat_kkh:.2f}%/năm",
]

if loai_gui == "Tiết kiệm Không kỳ hạn":
    tien_lai_nhan = tinh_lai_don(so_tien_gui, lai_suat_kkh, so_ngay_thuc_gui)
    tong_tien_nhan = so_tien_gui + tien_lai_nhan

    ai_context_lines.extend(
        [
            f"- Tiền lãi thực nhận: {format_vnd(tien_lai_nhan)}",
            f"- Tổng tiền nhận về: {format_vnd(tong_tien_nhan)}",
        ]
    )

    st.subheader("📊 Kết quả Tiết kiệm Không kỳ hạn")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tiền gốc", format_vnd(so_tien_gui))
    c2.metric("Tiền lãi thực nhận", format_vnd(tien_lai_nhan))
    c3.metric("Tổng tiền nhận về", format_vnd(tong_tien_nhan))
    c4.metric("Số ngày thực gửi", f"{so_ngay_thuc_gui} ngày")

    st.write(f"**Tiền gốc bằng chữ:** {chuoi_bang_chu_tu_dong}")
    st.write(f"**Tổng thực nhận bằng chữ:** {so_tien_bang_chu(tong_tien_nhan)}")
    st.info(
        f"Tiền gửi không kỳ hạn không có ngày đáo hạn cố định. "
        f"Khách hàng có thể rút bất kỳ lúc nào (ngày rút dự kiến: **{ngay_rut.strftime('%d/%m/%Y')}**) "
        f"và hưởng mức lãi suất không kỳ hạn **{lai_suat_kkh:.2f}%/năm**."
    )

else:
    ket_qua = tinh_lai_co_ky_han(
        goc=so_tien_gui,
        ngay_gui=ngay_gui,
        ngay_rut=ngay_rut,
        ky_han_thang=ky_han_thang,
        lai_suat_ky_han=lai_suat_ky_han,
        lai_suat_kkh=lai_suat_kkh,
        phuong_thuc=phuong_thuc_lai,
    )

    ngay_dao_han_dau = ket_qua["ngay_dao_han_dau"]

    ai_context_lines.extend(
        [
            f"- Kỳ hạn: {ky_han_thang} tháng (Đáo hạn kỳ 1: {ngay_dao_han_dau.strftime('%d/%m/%Y')})",
            f"- Phương thức tính lãi: {phuong_thuc_lai}",
            f"- Lãi suất có kỳ hạn: {lai_suat_ky_han:.2f}%/năm",
            f"- Trạng thái rút: {ket_qua['trang_thai']}",
            f"- Tổng tiền lãi nhận: {format_vnd(ket_qua['tong_lai'])}",
            f"- Tổng gốc + lãi nhận về: {format_vnd(ket_qua['tong_nhan'])}",
        ]
    )

    # --- HIỂN THỊ TỔNG QUAN ---
    st.subheader("📊 Bảng Tổng Hợp Kết Quả Tiền Gửi")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Tiền gốc ban đầu", format_vnd(so_tien_gui))
    col2.metric("Tổng tiền lãi nhận", format_vnd(ket_qua["tong_lai"]))
    col3.metric("Tổng gốc + lãi", format_vnd(ket_qua["tong_nhan"]))
    col4.metric("Số ngày thực gửi", f"{ket_qua['so_ngay_thuc_gui']} ngày")

    col_d1, col_d2, col_d3 = st.columns(3)
    col_d1.write(f"**Ngày gửi:** {ngay_gui.strftime('%d/%m/%Y')}")
    col_d2.write(f"**Ngày đáo hạn kỳ 1:** {ngay_dao_han_dau.strftime('%d/%m/%Y')} ({ky_han_thang} tháng)")
    col_d3.write(f"**Ngày rút tiền:** {ngay_rut.strftime('%d/%m/%Y')}")

    st.markdown(
        f"- **Số tiền gốc bằng chữ:** *{chuoi_bang_chu_tu_dong}*\n"
        f"- **Tổng thực nhận bằng chữ:** *{so_tien_bang_chu(ket_qua['tong_nhan'])}*"
    )

    # --- BẢNG KÊ CHI TIẾT TỪNG CHU KỲ ---
    st.subheader("📑 Bảng kê chi tiết tính lãi")
    df_hien_thi = ket_qua["bang_ke"].copy()
    for col in ["Gốc tính lãi", "Tiền lãi kỳ", "Tổng cuối kỳ"]:
        df_hien_thi[col] = df_hien_thi[col].apply(format_vnd)
    df_hien_thi["Lãi suất áp dụng (%/năm)"] = df_hien_thi["Lãi suất áp dụng (%/năm)"].apply(
        lambda x: f"{x:.2f}%"
    )
    st.dataframe(df_hien_thi, use_container_width=True, hide_index=True)

    # ==========================================
    # PHÂN TÍCH RÚT TRƯỚC HẠN & VAY THẾ CHẤP SỔ TIẾT KIỆM
    # ==========================================
    if ket_qua["trang_thai"] == "RUT_TRUOC_HAN":
        st.divider()
        st.error(
            f"⚠️ **CẢNH BÁO RÚT TRƯỚC KỲ HẠN:** Ngày rút ({ngay_rut.strftime('%d/%m/%Y')}) "
            f"sớm hơn ngày đáo hạn ({ngay_dao_han_dau.strftime('%d/%m/%Y')}) "
            f"**{(ngay_dao_han_dau - ngay_rut).days} ngày**."
        )

        so_ngay_du_han = (ngay_dao_han_dau - ngay_gui).days
        so_ngay_con_lai = (ngay_dao_han_dau - ngay_rut).days
        lai_neu_giu_den_han = tinh_lai_don(so_tien_gui, lai_suat_ky_han, so_ngay_du_han)
        lai_bi_mat_neu_tat_toan = lai_neu_giu_den_han - ket_qua["tong_lai"]

        st.markdown(
            f"""
            ### ⚖️ Quy định khi rút tiền trước hạn (Thông tư 04/2022/TT-NHNN)
            1. **Rút toàn bộ sổ tiết kiệm:** Toàn bộ số tiền gốc **{format_vnd(so_tien_gui)}** sẽ chỉ được hưởng **lãi suất không kỳ hạn ({lai_suat_kkh:.2f}%/năm)** cho {so_ngay_thuc_gui} ngày thực gửi. Tiền lãi nhận được là **{format_vnd(ket_qua['tong_lai'])}** (mất cơ hội nhận **{format_vnd(lai_bi_mat_neu_tat_toan)}** so với chờ đến đáo hạn).
            2. **Rút một phần tiền gốc (nếu ngân hàng hỗ trợ):** Chỉ **phần tiền rút trước hạn** chịu lãi suất không kỳ hạn ({lai_suat_kkh:.2f}%/năm); **phần tiền gốc còn lại** vẫn giữ nguyên lãi suất có kỳ hạn ({lai_suat_ky_han:.2f}%/năm) đến ngày đáo hạn.
            """
        )

        # --- CÔNG CỤ SO SÁNH CPA: RÚT 1 PHẦN vs VAY THẾ CHẤP SỔ ---
        st.subheader("💡 Phân tích CPA: Rút trước hạn vs. Vay thế chấp sổ tiết kiệm")

        col_opt1, col_opt2 = st.columns(2)
        with col_opt1:
            so_tien_can_dung = st.number_input(
                "Số tiền thực tế khách hàng đang cần gấp (VNĐ):",
                min_value=1_000_000,
                max_value=int(so_tien_gui),
                value=int(so_tien_gui),
                step=10_000_000,
                format="%d",
            )
        with col_opt2:
            bien_do_vay = st.number_input(
                "Biên độ lãi suất vay cầm cố sổ (+%/năm trên lãi suất sổ):",
                min_value=0.5,
                max_value=8.0,
                value=2.0,
                step=0.25,
                format="%.2f",
            )

        lai_suat_vay = lai_suat_ky_han + bien_do_vay

        # Phương án 1: Tất toán toàn bộ sổ trước hạn
        lai_rong_pa1 = ket_qua["tong_lai"]

        # Phương án 2: Rút một phần trước hạn (chỉ rút đúng số tiền cần)
        phan_con_lai = so_tien_gui - so_tien_can_dung
        lai_phan_rut = tinh_lai_don(so_tien_can_dung, lai_suat_kkh, so_ngay_thuc_gui)
        lai_phan_giu_lai = tinh_lai_don(phan_con_lai, lai_suat_ky_han, so_ngay_du_han)
        lai_rong_pa2 = lai_phan_rut + lai_phan_giu_lai

        # Phương án 3: Vay thế chấp sổ tiết kiệm đúng số tiền cần cho đến ngày đáo hạn
        chi_phi_lai_vay = tinh_lai_don(so_tien_can_dung, lai_suat_vay, so_ngay_con_lai)
        lai_rong_pa3 = lai_neu_giu_den_han - chi_phi_lai_vay

        df_so_sanh = pd.DataFrame(
            [
                {
                    "Phương án": "1. Tất toán toàn bộ sổ trước hạn",
                    "Lãi tiết kiệm nhận được": format_vnd(lai_rong_pa1),
                    "Chi phí lãi vay": format_vnd(0),
                    "Lợi ích lãi ròng cuối cùng": format_vnd(lai_rong_pa1),
                    "Ghi chú": f"Toàn bộ gốc hưởng lãi KKH {lai_suat_kkh:.2f}%/năm",
                },
                {
                    "Phương án": "2. Rút một phần trước hạn (TT04)",
                    "Lãi tiết kiệm nhận được": format_vnd(lai_rong_pa2),
                    "Chi phí lãi vay": format_vnd(0),
                    "Lợi ích lãi ròng cuối cùng": format_vnd(lai_rong_pa2),
                    "Ghi chú": f"Rút {format_vnd(so_tien_can_dung)} (KKH), giữ {format_vnd(phan_con_lai)} (có kỳ hạn)",
                },
                {
                    "Phương án": "3. Vay thế chấp sổ tiết kiệm",
                    "Lãi tiết kiệm nhận được": format_vnd(lai_neu_giu_den_han),
                    "Chi phí lãi vay": format_vnd(chi_phi_lai_vay),
                    "Lợi ích lãi ròng cuối cùng": format_vnd(lai_rong_pa3),
                    "Ghi chú": f"Vay {format_vnd(so_tien_can_dung)} trong {so_ngay_con_lai} ngày, lãi vay {lai_suat_vay:.2f}%/năm",
                },
            ]
        )

        st.table(df_so_sanh)

        # Khuyến nghị tự động từ CPA
        ket_qua_pa = {
            "Tất toán toàn bộ sổ trước hạn": lai_rong_pa1,
            "Rút một phần trước hạn (theo TT04/2022)": lai_rong_pa2,
            "Vay thế chấp sổ tiết kiệm đến ngày đáo hạn": lai_rong_pa3,
        }
        pa_toi_uu = max(ket_qua_pa, key=ket_qua_pa.get)
        chenh_lech_so_voi_tat_toan = ket_qua_pa[pa_toi_uu] - lai_rong_pa1

        ai_context_lines.extend(
            [
                f"- Số ngày còn lại đến đáo hạn: {so_ngay_con_lai} ngày",
                f"- Số tiền cần dùng gấp: {format_vnd(so_tien_can_dung)}",
                f"- Lãi suất vay thế chấp sổ: {lai_suat_vay:.2f}%/năm",
                f"- PA1 (Tất toán toàn bộ): lãi ròng {format_vnd(lai_rong_pa1)}",
                f"- PA2 (Rút 1 phần TT04): lãi ròng {format_vnd(lai_rong_pa2)}",
                f"- PA3 (Vay thế chấp sổ): lãi ròng {format_vnd(lai_rong_pa3)} (chi phí lãi vay {format_vnd(chi_phi_lai_vay)})",
                f"- Phương án CPA tối ưu: {pa_toi_uu}",
            ]
        )

        if pa_toi_uu == "Vay thế chấp sổ tiết kiệm đến ngày đáo hạn":
            st.success(
                f"🏆 **Khuyến nghị CPA:** Nên chọn **{pa_toi_uu}**. "
                f"Phương án này giúp giữ nguyên lãi suất có kỳ hạn cho toàn bộ sổ và mang lại lợi ích ròng cao nhất "
                f"(**{format_vnd(lai_rong_pa3)}**), tiết kiệm được **{format_vnd(chenh_lech_so_voi_tat_toan)}** "
                f"so với tất toán toàn bộ trước hạn."
            )
        else:
            st.info(
                f"🏆 **Khuyến nghị CPA:** Nên chọn **{pa_toi_uu}** (lợi ích ròng: **{format_vnd(ket_qua_pa[pa_toi_uu])}**). "
                f"Do thời gian còn lại đến ngày đáo hạn khá dài ({so_ngay_con_lai} ngày), chi phí lãi vay thế chấp "
                f"({format_vnd(chi_phi_lai_vay)}) cao hơn phần lãi tiết kiệm bảo toàn được."
            )

# ==========================================
# CHATBOT TƯ VẤN TÀI CHÍNH GEMINI
# ==========================================
st.divider()
st.subheader(f"🤖 Trợ lý AI Tư vấn Tài chính CPA (`{GEMINI_MODEL}`)")
st.caption("Đặt câu hỏi về sổ tiết kiệm hiện tại, chiến lược chia nhỏ sổ, lãi kép, hoặc quy định NHNN.")

if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = []

system_prompt = (
    "Bạn là một chuyên gia tư vấn tài chính cá nhân và kế toán công chứng (CPA) tại Việt Nam. "
    "Hãy trả lời ngắn gọn, chính xác, dễ hiểu bằng tiếng Việt, bám sát Thông tư 14/2017/TT-NHNN "
    "và Thông tư 04/2022/TT-NHNN.\n\n"
    "Dưới đây là dữ liệu sổ tiết kiệm khách hàng đang tính trên màn hình:\n"
    + "\n".join(ai_context_lines)
)

# Hiển thị lịch sử hội thoại
for message in st.session_state.chat_messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# Ô nhập câu hỏi
if prompt := st.chat_input("Nhập câu hỏi của bạn (VD: Có nên chia nhỏ sổ tiết kiệm này không?)"):
    client = get_ai_client()
    if client is None:
        st.error("⚠️ Chưa tìm thấy `GOOGLE_API_KEY`. Hãy thêm vào `.streamlit/secrets.toml` hoặc biến môi trường.")
    else:
        st.session_state.chat_messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("Đang phân tích..."):
                try:
                    reply = goi_gemini_chatbot(
                        client=client,
                        system_prompt=system_prompt,
                        messages=st.session_state.chat_messages,
                    )
                    st.markdown(reply)
                    st.session_state.chat_messages.append({"role": "assistant", "content": reply})
                except Exception as e:
                    st.error(f"Lỗi khi gọi Gemini API: {e}")
