import streamlit as st
import pandas as pd
import plotly.express as px
import re

# ตั้งค่าหน้าเว็บให้เป็นแบบกว้าง (Wide Mode) เพื่อความสวยงามของแดชบอร์ด
st.set_page_config(
    page_title="ระบบวิเคราะห์ร่างงบประมาณแผ่นดิน",
    page_icon="📊",
    layout="wide"
)

# --- 1. ฟังก์ชันการโหลดและทำความสะอาดข้อมูล (Backend Processing with Caching) ---

@st.cache_data
def load_clean_budget_data(file):
    """โหลดไฟล์งบประมาณหลัก และทำความสะอาดตัวเลข"""
    if file is None:
        return None
    
    # อ่านไฟล์ Excel
    df = pd.read_excel(file)
    
    # ทำความสะอาดข้อมูลตัวเลข (รองรับกรณีมี comma หรือเป็นข้อความ)
    if 'งบประมาณ' in df.columns:
        df['งบประมาณ'] = df['งบประมาณ'].astype(str).str.replace(',', '')
        df['งบประมาณ'] = pd.to_numeric(df['งบประมาณ'], errors='coerce').fillna(0)
        
    return df

@st.cache_data
def load_mapping_data(file):
    """โหลดไฟล์ตารางจับคู่หน่วยงาน"""
    if file is None:
        return None
    df = pd.read_excel(file)
    # ตัดช่องว่างในชื่อคอลัมน์และข้อมูลเพื่อป้องกัน Bug
    df.columns = df.columns.str.strip()
    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()
    return df

def apply_mapping_and_filter(df, mapping_df, selected_ministries):
    """รวมข้อมูลกับตาราง Mapping และกรองตามกระทรวงที่เลือก"""
    if df is None:
        return None, None
    
    df_processed = df.copy()
    mapped_units = pd.DataFrame() # สำหรับเก็บรายชื่อหน่วยงานที่ย้ายสังกัด
    
    # กระบวนการย้ายสังกัด (Mapping)
    if mapping_df is not None and 'หน่วยงาน' in mapping_df.columns and 'กระทรวงใหม่' in mapping_df.columns:
        # ดึงเฉพาะคอลัมน์ที่จำเป็นมาทำ Mapping
        map_sub = mapping_df[['หน่วยงาน', 'กระทรวงใหม่']].drop_duplicates()
        
        # Merge ข้อมูล
        df_processed = df_processed.merge(map_sub, on='หน่วยงาน', how='left')
        
        # หาหน่วยงานที่ถูกเปลี่ยนกระทรวงจริง
        changed_mask = df_processed['กระทรวงใหม่'].notna() & (df_processed['กระทรวง'] != df_processed['กระทรวงใหม่'])
        mapped_units = df_processed[changed_mask][['หน่วยงาน', 'กระทรวง', 'กระทรวงใหม่']].drop_duplicates()
        
        # แทนที่กระทรวงเดิมด้วยกระทรวงใหม่
        df_processed['กระทรวง'] = df_processed['กระทรวงใหม่'].fillna(df_processed['กระทรวง'])
        df_processed.drop(columns=['กระทรวงใหม่'], inplace=True)
        
    # ฟิลเตอร์กรองข้อมูลตามกระทรวงที่เลือกใน Sidebar
    if selected_ministries:
        df_processed = df_processed[df_processed['กระทรวง'].isin(selected_ministries)]
        
    return df_processed, mapped_units

@st.cache_data
def clean_plan_name_series(series):
    """ฟังก์ชันตัดคำนำหน้าแผนงานด้วย Regular Expression (Vectorized) เพื่อเพิ่มความเร็ว"""
    # กำหนดคำนำหน้าที่ต้องการตัดออก
    prefixes = r"^(แผนงานบูรณาการ|แผนงานยุทธศาสตร์|แผนงานพื้นฐาน|แผนงานประจำ)\s*"
    # ใช้ regex ในการลบคำนำหน้าออก
    return series.astype(str).str.replace(prefixes, '', regex=True).str.strip()


# --- 2. ส่วนแสดงผลหน้าบ้าน (Sidebar Input & Filter) ---

st.sidebar.title("📁 คลังข้อมูล & ตัวกรอง")
st.sidebar.markdown("---")

# ช่องอัปโหลดไฟล์ 3 ช่อง
current_file = st.sidebar.file_uploader("1. ไฟล์งบประมาณปีปัจจุบัน (.xlsx)", type=["xlsx"])
old_file = st.sidebar.file_uploader("2. ไฟล์งบประมาณปีเก่า (.xlsx) [สําหรับ YoY]", type=["xlsx"])
mapping_file = st.sidebar.file_uploader("3. ไฟล์ตารางจับคู่หน่วยงาน (.xlsx)", type=["xlsx"])

# โหลดข้อมูลเข้า Cache หลังบ้าน
df_current_raw = load_clean_budget_data(current_file)
df_old_raw = load_clean_budget_data(old_file)
df_mapping = load_mapping_data(mapping_file)

# ตัวแปรควบคุมการสลับกระทรวงและกรองกระทรวง
selected_ministries = []
df_current = None
df_old = None
mapped_summary = pd.DataFrame()

if df_current_raw is not None:
    # ดึงรายชื่อกระทรวงทั้งหมด (หลังจับคู่) ออกมาก่อน เพื่อให้เลือกใน Multiselect ได้แม่นยำ
    temp_df, mapped_summary = apply_mapping_and_filter(df_current_raw, df_mapping, [])
    all_ministries = sorted(temp_df['กระทรวง'].unique().tolist())
    
    st.sidebar.markdown("### 🔍 ตัวกรองกระทรวง")
    selected_ministries = st.sidebar.multiselect("เลือกกระทรวงที่ต้องการวิเคราะห์ (ปล่อยว่างถ้าต้องการดูทั้งหมด)", options=all_ministries)
    
    # นำตัวกรองมาประยุกต์ใช้จริงกับทั้งปีเก่าและปีใหม่
    df_current, mapped_summary = apply_mapping_and_filter(df_current_raw, df_mapping, selected_ministries)
    if df_old_raw is not None:
        df_old, _ = apply_mapping_and_filter(df_old_raw, df_mapping, selected_ministries)

    # แสดงตารางสรุปหน่วยงานที่ย้ายสังกัดสั้นๆ ใน Sidebar
    if df_mapping is not None and not mapped_summary.empty:
        st.sidebar.markdown("### 🔄 ตรวจพบหน่วยงานย้ายสังกัด")
        st.sidebar.dataframe(mapped_summary.head(20), use_container_width=True, hide_index=True)


# --- 3. ส่วนแสดงผลหลัก (Main Content & Tabs) ---

st.title("📊 ระบบวิเคราะห์และติดตามร่างงบประมาณแผ่นดิน")
st.markdown("ระบบแอปพลิเคชันอัจฉริยะเพื่อการบริหารและเจาะลึกข้อมูลโครงสร้างงบประมาณ")

if df_current is None:
    st.info("💡 กรุณาอัปโหลด 'ไฟล์งบประมาณปีปัจจุบัน' ที่แถบเมนูด้านซ้ายเพื่อเริ่มต้นใช้งานระบบ")
else:
    # สร้างหน้าจอแบบ 3 Tabs
    tab1, tab2, tab3 = st.tabs([
        "📈 แดชบอร์ดหลักและรายกระทรวง", 
        "🔄 เปรียบเทียบงบประมาณข้ามปี (YoY)", 
        "🧩 วิเคราะห์แผนงานเปลี่ยนชื่อ"
    ])
    
    # ---------------------------------------------------------
    # Tabที่ 1: แดชบอร์ดหลักและรายกระทรวง (Main Dashboard)
    # ---------------------------------------------------------
    with tab1:
        st.header("ภาพรวมงบประมาณแผ่นดินปีปัจจุบัน")
        
        # 1. KPI Cards
        total_budget = df_current['งบประมาณ'].sum()
        total_rows = len(df_current)
        
        col1, col2 = st.columns(2)
        with col1:
            st.metric(label="💰 ยอดงบประมาณรวม (บาท)", value=f"{total_budget:,.2f}")
        with col2:
            st.metric(label="📋 จำนวนรายการข้อมูล (แถว)", value=f"{total_rows:,}")
            
        st.markdown("---")
        
        # 2. ตารางสรุปรายกระทรวง เรียงจากมากไปน้อย + สัดส่วน %
        st.subheader("🏢 สรุปงบประมาณจำแนกตามกระทรวง")
        
        df_ministry = df_current.groupby('กระทรวง')['งบประมาณ'].sum().reset_index()
        df_ministry = df_ministry.sort_values(by='งบประมาณ', ascending=False)
        df_ministry['สัดส่วนร้อยละ (%)'] = (df_ministry['งบประมาณ'] / total_budget) * 100
        
        # จัดฟอร์แมตเพื่อการแสดงผลที่สวยงาม
        df_ministry_display = df_ministry.copy()
        df_ministry_display['งบประมาณ'] = df_ministry_display['งบประมาณ'].map('{:,.2f}'.format)
        df_ministry_display['สัดส่วนร้อยละ (%)'] = df_ministry_display['สัดส่วนร้อยละ (%)'].map('{:.2f}%'.format)
        
        col_table, col_chart = st.columns([1, 1])
        with col_table:
            st.dataframe(df_ministry_display, use_container_width=True, hide_index=True)
            
        with col_chart:
            # กราฟแท่ง Plotly
            fig_min = px.bar(
                df_ministry.head(15), # แสดง Top 15 กระทรวงสูงสุดในกราฟเพื่อความสวยงาม
                x='งบประมาณ', 
                y='กระทรวง', 
                orientation='h',
                title='แผนภูมิ Top 15 กระทรวงที่มีงบประมาณสูงสุด',
                labels={'งบประมาณ': 'งบประมาณ (บาท)', 'กระทรวง': 'กระทรวง'},
                color='งบประมาณ',
                color_continuous_scale='Blues'
            )
            fig_min.update_layout(yaxis={'categoryorder':'total ascending'}, showlegend=False)
            st.plotly_chart(fig_min, use_container_width=True)
            
        st.markdown("---")
        
        # 3. การจัดกลุ่มงบยุทธศาสตร์ (Drill-down)
        st.subheader("🔍 เจาะลึกแผนงานและโครงการ (Drill-down)")
        
        # สร้างคอลัมน์ แผนงานหลัก โดยมีกฎ: ถ้าคำว่า ยุทธศาสตร์ อยู่ในชื่อแผนงาน ให้ยุบเป็น แผนงานยุทธศาสตร์ (ภาพรวม)
        df_current['แผนงานหลัก'] = df_current['แผนงาน'].apply(
            lambda x: "แผนงานยุทธศาสตร์ (ภาพรวม)" if "ยุทธศาสตร์" in str(x) else x
        )
        
        # ให้ผู้ใช้เลือกกลุ่มแผนงานหลัก
        unique_main_plans = sorted(df_current['แผนงานหลัก'].unique().tolist())
        selected_main_plan = st.selectbox("เลือกกลุ่มแผนงานหลักเพื่อเจาะลึกโครงการภายใน:", unique_main_plans)
        
        # กรองข้อมูลตามที่เลือกเพื่อไปแสดงตารางดีเทล
        df_drilldown = df_current[df_current['แผนงานหลัก'] == selected_main_plan]
        
        # แสดงตารางดีเทลจำกัดไว้ที่ 100 แถวแรกเพื่อป้องกันหน้าเว็บค้าง
        st.markdown(f"**แสดงรายละเอียดโครงการภายใต้ '{selected_main_plan}' (แสดงผล 100 แถวแรกที่มีงบสูงสุดเพื่อความรวดเร็ว):**")
        df_drilldown_display = df_drilldown[['หน่วยงาน', 'แผนงาน', 'ผลผลิต/โครงการ', 'งบประมาณ']].sort_values(by='งบประมาณ', ascending=False).head(100)
        
        # ฟอร์แมตตัวเลขในตารางดีเทล
        df_drilldown_display['งบประมาณ'] = df_drilldown_display['งบประมาณ'].map('{:,.2f}'.format)
        st.dataframe(df_drilldown_display, use_container_width=True, hide_index=True)


    # ---------------------------------------------------------
    # Tab ที่ 2: เปรียบเทียบงบประมาณข้ามปี (YoY Comparison)
    # ---------------------------------------------------------
    with tab2:
        st.header("การวิเคราะห์งบประมาณเปรียบเทียบปีเก่า VS ปีปัจจุบัน (YoY)")
        
        if df_old is None:
            st.warning("⚠️ กรุณาอัปโหลด 'ไฟล์งบประมาณปีเก่า' ที่แถบเมนูด้านซ้ายเพื่อใช้งานระบบเปรียบเทียบ YoY")
        else:
            # สรุปงบรายกระทรวงของแต่ละปี
            min_old = df_old.groupby('กระทรวง')['งบประมาณ'].sum().reset_index().rename(columns={'งบประมาณ': 'งบปีเก่า'})
            min_cur = df_current.groupby('กระทรวง')['งบประมาณ'].sum().reset_index().rename(columns={'งบประมาณ': 'งบปีปัจจุบัน'})
            
            # รวมตารางด้วยกันแบบ Outer Join ป้องกันข้อมูลบางกระทรวงที่มีปีเดียวตกหล่น
            df_yoy = pd.merge(min_cur, min_old, on='กระทรวง', how='outer').fillna(0)
            
            # คำนวณผลต่างและร้อยละการเปลี่ยนแปลง
            df_yoy['ผลต่าง (บาท)'] = df_yoy['งบปีปัจจุบัน'] - df_yoy['งบปีเก่า']
            df_yoy['อัตราการเปลี่ยนแปลง (% Change)'] = (df_yoy['ผลต่าง (บาท)'] / df_yoy['งบปีเก่า']) * 100
            # จัดการกรณีสัดส่วนเป็น Infinity หรือ NaN เนื่องจากปีเก่าเป็น 0
            df_yoy['อัตราการเปลี่ยนแปลง (% Change)'] = df_yoy['อัตราการเปลี่ยนแปลง (% Change)'].replace([float('inf'), float('-inf')], 100).fillna(0)
            
            df_yoy = df_yoy.sort_values(by='งบปีปัจจุบัน', ascending=False)
            
            # จัดฟอร์แมตสำหรับการแสดงผลตารางหน้าบ้าน
            df_yoy_display = df_yoy.copy()
            df_yoy_display['งบปีปัจจุบัน'] = df_yoy_display['งบปีปัจจุบัน'].map('{:,.2f}'.format)
            df_yoy_display['งบปีเก่า'] = df_yoy_display['งบปีเก่า'].map('{:,.2f}'.format)
            df_yoy_display['ผลต่าง (บาท)'] = df_yoy_display['ผลต่าง (บาท)'].map('{:+,.2f}'.format)
            df_yoy_display['อัตราการเปลี่ยนแปลง (% Change)'] = df_yoy_display['อัตราการเปลี่ยนแปลง (% Change)'].map('{:+.2f}%'.format)
            
            st.dataframe(df_yoy_display, use_container_width=True, hide_index=True)
            
            st.markdown("---")
            
            # กราฟแท่งเปรียบเทียบแบบคู่ขนาน (Grouped Bar Chart)
            st.subheader("📊 แผนภูมิเปรียบเทียบงบประมาณรายกระทรวง")
            
            # ปรับรูปร่างข้อมูล (Melt) เพื่อทำกราฟ Grouped Bar Chart ของ Plotly
            df_yoy_melted = df_yoy.head(10).melt(id_vars=['กระทรวง'], value_vars=['งบปีเก่า', 'งบปีปัจจุบัน'], 
                                                 var_name='ปีงบประมาณ', value_name='งบประมาณ (บาท)')
            
            fig_yoy = px.bar(
                df_yoy_melted,
                x='กระทรวง',
                y='งบประมาณ (บาท)',
                color='ปีงบประมาณ',
                barmode='group',
                title='เปรียบเทียบโครงสร้างงบประมาณ Top 10 กระทรวงหลัก (ปีเก่า vs ปีปัจจุบัน)',
                color_discrete_sequence=px.colors.qualitative.Pastel
            )
            st.plotly_chart(fig_yoy, use_container_width=True)


    # ---------------------------------------------------------
    # Tab ที่ 3: วิเคราะห์แผนงานเปลี่ยนชื่อ (Suffix-based Plan Matching)
    # ---------------------------------------------------------
    with tab3:
        st.header("การวิเคราะห์แผนงานข้ามปีด้วยเทคนิคชำระล้างคำนำหน้า (Suffix Matching)")
        st.markdown("""
        > **ประโยชน์:** ในระบบราชการ ชื่อแผนงานมักถูกเปลี่ยนประเภทคำนำหน้า เช่น จาก *'แผนงานบูรณาการ...'* ไปเป็น *'แผนงานยุทธศาสตร์...'*
        > ฟังก์ชันนี้ทำการตัดคำนำหน้าออก เพื่อให้ระบบสามารถ 'จับคู่เชื่อมข้อมูล' แผนงานที่เป็นแกนสำคัญเดียวกันได้อย่างแม่นยำแม้ย้ายประเภท
        """)
        
        if df_old is None:
            st.warning("⚠️ กรุณาอัปโหลด 'ไฟล์งบประมาณปีเก่า' ที่แถบเมนูด้านซ้ายเพื่อใช้งานระบบวิเคราะห์แผนงาน")
        else:
            # ใช้ฟังก์ชันตัดคำนำหน้าผ่านระบบ Cache หลังบ้าน
            df_cur_plan = df_current.copy()
            df_old_plan = df_old.copy()
            
            df_cur_plan['ชื่อแกนหลักแผนงาน'] = clean_plan_name_series(df_cur_plan['แผนงาน'])
            df_old_plan['ชื่อแกนหลักแผนงาน'] = clean_plan_name_series(df_old_plan['แผนงาน'])
            
            # Group ข้อมูลตามชื่อแกนหลักแผนงาน
            plan_cur_grouped = df_cur_plan.groupby('ชื่อแกนหลักแผนงาน')['งบประมาณ'].sum().reset_index().rename(columns={'งบประมาณ': 'งบปีปัจจุบัน'})
            plan_old_grouped = df_old_plan.groupby('ชื่อแกนหลักแผนงาน')['งบประมาณ'].sum().reset_index().rename(columns={'งบประมาณ': 'งบปีเก่า'})
            
            # รวมตารางเข้าด้วยกันเพื่อเปรียบเทียบ
            df_plan_match = pd.merge(plan_cur_grouped, plan_old_grouped, on='ชื่อแกนหลักแผนงาน', how='inner')
            
            # คำนวณความต่าง
            df_plan_match['ผลต่าง (บาท)'] = df_plan_match['งบปีปัจจุบัน'] - df_plan_match['งบปีเก่า']
            df_plan_match['% Change'] = (df_plan_match['ผลต่าง (บาท)'] / df_plan_match['งบปีเก่า']) * 100
            df_plan_match['% Change'] = df_plan_match['% Change'].replace([float('inf'), float('-inf')], 100).fillna(0)
            
            df_plan_match = df_plan_match.sort_values(by='งบปีปัจจุบัน', ascending=False)
            
            st.subheader(f"🧩 แผนงานที่จับคู่สำเร็จจากแกนหลัก (พบทัังหมด {len(df_plan_match):,} แผนงาน)")
            st.markdown("แสดงผล 100 แผนงานหลักแรกที่มีงบประมาณปีปัจจุบันสูงสุด:")
            
            # จัดฟอร์แมตข้อมูลดิสเพลย์
            df_plan_match_disp = df_plan_match.head(100).copy()
            df_plan_match_disp['งบปีปัจจุบัน'] = df_plan_match_disp['งบปีปัจจุบัน'].map('{:,.2f}'.format)
            df_plan_match_disp['งบปีเก่า'] = df_plan_match_disp['งบปีเก่า'].map('{:,.2f}'.format)
            df_plan_match_disp['ผลต่าง (บาท)'] = df_plan_match_disp['ผลต่าง (บาท)'].map('{:+,.2f}'.format)
            df_plan_match_disp['% Change'] = df_plan_match_disp['% Change'].map('{:+.2f}%'.format)
            
            st.dataframe(df_plan_match_disp, use_container_width=True, hide_index=True)