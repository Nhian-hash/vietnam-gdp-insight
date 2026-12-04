# V-MEST — Gói dữ liệu phân tích GDP Việt Nam

Gói này chuẩn bị các tệp thay thế cho dữ liệu mà notebook hiện tại đọc, đồng thời bổ sung dữ liệu thực GDP và CPI để mở rộng hệ thống.

## Cấu trúc thư mục

- `api/`, `dashboard.html`, `assets/` — ứng dụng FastAPI và giao diện.
- `data/nso/`, `data/world_bank/`, `data/imf/` — dữ liệu gốc và dữ liệu chuẩn hóa, xếp theo nguồn.
- `data/derived/` — bảng phân tích, so sánh, kiểm định và kết quả dự báo.
- `data_versions/` — các snapshot dữ liệu đã phát hành.
- `scripts/` — script tải, xử lý, phân tích và dựng dashboard.
- `docs/analysis/`, `docs/guides/` — báo cáo phân tích và hướng dẫn sử dụng.
- `notebooks/` — notebook làm việc cục bộ; nội dung cá nhân không được đưa lên GitHub.
- `outputs/design_previews/` — ảnh xem trước thiết kế cục bộ, không dùng khi chạy ứng dụng.


## Trang giới thiệu và truy cập dashboard

- `index.html` là trang giới thiệu độc lập, dùng logo V-MEST hiện có và các số liệu phạm vi đã xác nhận trong manifest.
- `dashboard.html` giữ nguyên các phân hệ hiện có; trên Render có thể mở bằng `/dashboard` hoặc `/dashboard.html`.
- Các liên kết chức năng dùng fragment như `dashboard.html#macro`; Dashboard đọc fragment khi mở, làm mới và khi dùng Back/Forward.
- Trang giới thiệu dùng `assets/vmest-intro.css` và `assets/vmest-intro.js`; hiệu ứng chuyển tài liệu dùng được ở trình duyệt hỗ trợ View Transition API, còn lại điều hướng liên kết thông thường vẫn hoạt động.
- `Intro.dc.html` từ thư mục tham khảo là mẫu thiết kế. Runtime export (`support.js`, `vendor/react*.js`, `x-dc`, `DCLogic`) không được đưa vào ứng dụng.

## Đã cập nhật

- GDP danh nghĩa Việt Nam theo USD hiện hành đến **2025** từ World Bank. Giá trị 2025 mới nhất trong API là khoảng **514,70 tỷ USD**; 2024 là **476,32 tỷ USD**.
- Cập nhật mới nhất về tăng trưởng GDP trong năm 2026 từ Cục Thống kê: quý I **8,15%**, quý II **8,81%**, quý III **9,95%** so với cùng kỳ; 9 tháng tăng **9,01%**. Đây là tốc độ tăng trưởng ước tính, không phải quy mô GDP.
- GDP giá cố định năm 2015 và tăng trưởng GDP thực đến 2025 được lưu riêng để dùng làm mục tiêu dự báo phù hợp hơn với tăng trưởng kinh tế.
- Bổ sung mức GDP thực theo quý từ NSDP: giá so sánh 2010 từ 2010-Q1 đến 2025-Q4 (64 quan sát); tổng bốn quý được đối chiếu với GDP năm cùng workbook. Bộ mới hơn theo giá so sánh 2020 từ 2025-Q1 đến 2026-Q3 được lưu riêng, không nối hai năm gốc giá.
- CPI tháng theo gốc 2019 từ PXWeb của Tổng cục Thống kê cho 2020–2025; tháng 1–9/2026 được suy ra từ chỉ số tháng 12/2025 và mức tăng CPI lũy kế chính thức mà NSO công bố. Các giá trị 2026 có sai số làm tròn do tỷ lệ công bố được làm tròn đến 0,01 điểm phần trăm.
- Chuỗi GDP tháng được tính lại đến tháng 12/2025 để các biểu đồ hiện tại có thể đọc mốc năm mới nhất; giá trị năm được đặt tại tháng 12 tương ứng để tháng 12/2025 khớp GDP năm 2025.

## Tệp

CSV và tệp nguồn nằm trong các thư mục theo nguồn; xem `data/catalog.json` để tra đường dẫn đầy đủ. Các tên dưới đây là tên tệp, không còn nằm trực tiếp ở thư mục gốc dự án.

- `GDP_Vietnam_Annual.csv` — đầu vào CSV tương thích với notebook; ở `data/world_bank/processed/`, có `Nam_Goc`, `Year`, `Date`, `GDP_USD`, `GDP_USD_Billion`.
- `GDP_Vietnam_Annual.xlsx` — bản Excel đã sửa thang đo USD và cập nhật năm 2025; ở `data/world_bank/raw/`.
- `GDP_Vietnam_Monthly.csv` — chuỗi nội suy tương thích; ở `data/derived/compatibility/`.
- `du_lieu_gdp_quoc_gia_co_cau_nganh.csv` — GDP và ba nhóm giá trị gia tăng theo schema tiếng Việt.
- `du_lieu_gdp_thuc_va_tang_truong.csv` — GDP thực USD 2015 và tốc độ tăng trưởng GDP thực.
- `du_lieu_tang_truong_gdp_quy.csv` — tốc độ tăng GDP chính thức theo quý đến quý III/2026; một số chỉ tiêu ngành chỉ có cho quý III theo báo cáo nguồn.
- `du_lieu_gdp_quy_muc_thuc_gia_2010.csv`, `du_lieu_gdp_quy_muc_thuc_gia_2020.csv` — mức GDP thực quý theo hai năm gốc giá của workbook NSDP; xem manifest trước khi so sánh.
- `doi_chieu_gdp_thuc_quy_va_nam.csv` — đối chiếu tổng 4 quý với GDP năm cùng nguồn, giữ sai số công bố/ làm tròn để kiểm tra.
- `du_lieu_du_bao_gdp_quy_backtest.csv`, `so_sanh_hieu_qua_mo_hinh_gdp_quy.csv` — backtest theo quý trên mức GDP quan sát, tách biệt với dự báo năm bằng USD cố định 2015.
- `du_lieu_lam_phat_cpi.csv` — CPI chỉ số, ngày đầu tháng, đến 2026-09.
- `trang_thai_du_lieu.csv`, `refresh_manifest.json` — mốc dữ liệu, nguồn và ghi chú tình trạng từng chuỗi.
- `data/nso/`, `data/world_bank/`, `data/imf/` — dữ liệu nguồn và bảng chuẩn hóa do từng nhà cung cấp phát hành.
- `data/derived/` — các bảng ghép, so sánh, dự báo, kiểm định và dữ liệu tương thích.
- `scripts/refresh_data.mjs` — script tải lại WDI và PXWeb, rồi ghi tệp vào thư mục nguồn tương ứng.
- `du_lieu_chi_so_kinh_te_hang_nam.csv` — bảng năm ghép GDP, tỷ giá bình quân năm, thương mại, CPI, bán lẻ và FDI; có các tỷ lệ Trade/GDP, FDI/GDP và bán lẻ/GDP.
- `du_lieu_cpi_phan_tich_thang.csv`, `du_lieu_fx_bien_dong_thang.csv` — CPI MoM/YoY và tỷ giá MoM/YoY, biến động 12 tháng thường niên hóa; có cờ phân biệt CPI 2026 tái tạo.
- `du_lieu_so_sanh_co_cau_nganh.csv`, `du_lieu_so_sanh_nganh_2025.csv` — so sánh cơ cấu và biến động danh nghĩa của các khu vực kinh tế.
- `du_lieu_so_sanh_grdp_63_tinh_2025.csv`, `du_lieu_so_sanh_grdp_6_vung_2025.csv` — xếp hạng GRDP và GRDP/người; sáu vùng thống kê không cộng đồng thời với tỉnh thành phần.
- `du_lieu_so_sanh_iip_gdp_hang_nam.csv`, `du_lieu_so_sanh_tuong_quan_vi_mo.csv`, `du_lieu_so_sanh_cpi_ty_gia_thang.csv` — các bảng so sánh IIP–GDP theo độ trễ, tương quan vĩ mô và đối chiếu CPI–tỷ giá.
- `du_lieu_xuat_nhap_khau_thang_2026.csv`, `du_lieu_san_xuat_iip_thang_2026.csv` — dữ liệu NSO sơ bộ tháng 1–9/2026; IIP theo chỉ số gốc 2015=100.
- `du_lieu_iip_ban_le_xuat_nhap_khau.csv` — bảng tương thích gộp IIP, bán lẻ, xuất khẩu, nhập khẩu và cán cân thương mại theo tháng 1–9/2026.
- `du_lieu_fdi_giai_doan_1988_1990.csv` — số FDI gộp 3 năm theo nguồn; không chia thành các giá trị năm giả định.
- `du_lieu_phan_ra_gdp_thuc_hang_nam.csv`, `ket_qua_kiem_dinh_adf.csv` — chu kỳ/xu hướng HP và kiểm định dừng trên GDP thực năm quan sát.
- `du_lieu_du_bao_rolling_origin.csv`, `so_sanh_hieu_qua_mo_hinh_du_bao.csv` — dự báo ngoài mẫu cuốn chiếu, đối chiếu baseline với GRU/LSTM.
- `du_lieu_du_bao_gdp_thuc_den_2030.csv` — dự báo GDP thực 2026–2030 của Naive, Drift, xu hướng log tuyến tính, GRU và LSTM; đây là kịch bản mô hình, không phải số liệu chính thức.
- `du_lieu_du_bao_nhieu_chan_troi.csv`, `so_sanh_hieu_qua_mo_hinh_theo_chan_troi.csv` — dự báo kiểm thử rolling-origin và chỉ số đánh giá riêng cho chân trời 1–5 năm.
- `kiem_tra_chat_luong_du_lieu.csv`, `analysis_manifest.json`, `docs/analysis/bao_cao_phan_tich_du_lieu.md`, `docs/guides/goi_y_bo_sung_dashboard.md` — kiểm tra khóa trùng/thiếu, cân đối và miền dữ liệu (lần chạy hiện tại 45/45 đạt), cấu hình phân tích, nhận định kết quả và trạng thái phát triển dashboard.
- `data_version_manifest.json`, `data_versions/` và `scripts/snapshot_data.py` — mã phiên bản theo nội dung, bản kê nguồn/đầu vào và ZIP bất biến của các CSV chuẩn hóa cho mỗi phiên bản dữ liệu mới.
- Snapshot mới giữ thêm workbook GDP quý gốc và thời điểm tải. Đây là vintage theo thời điểm hệ thống thu thập; NSDP không cung cấp trong workbook các bản sửa đổi lịch sử theo ngày công bố, nên không thể khôi phục tập thông tin đã biết tại các năm gốc dự báo cũ.
- `dashboard.html` — dashboard ngoại tuyến theo từng trang: tổng quan KPI; EDA GDP; ba mục chuyển hướng riêng cho Nông–lâm–thủy sản, Công nghiệp–xây dựng và Dịch vụ; CPI/tỷ giá; ngoại thương/IIP; bán lẻ/FDI; GRDP; dự báo GDP đến 2030; quản lý nguồn và QA. Các trang ngành có bộ lọc, so sánh cấu trúc GDP hiện hành, tăng trưởng GDP thực, đóng góp và tải CSV. `scripts/build_dashboard.py` tạo lại dashboard từ các CSV cập nhật.
- `refresh_system.ps1` và `scripts/` — pipeline cập nhật/tải nguồn, trích xuất workbook, đánh giá mô hình, kiểm tra chất lượng và đóng gói snapshot có thể tái lập.

## Áp dụng dữ liệu và dashboard vào đồ án

Các tệp cùng tên như `GDP_Vietnam_Annual.csv`, `GDP_Vietnam_Annual.xlsx` và `GDP_Vietnam_Monthly.csv` đã được cập nhật để thay tệp dữ liệu cũ. Dashboard mới đọc trực tiếp các CSV trong gói này và chạy ngoại tuyến. Để cập nhật PBIX, mở **Transform data / Data source settings**, trỏ các truy vấn tới CSV mới rồi **Refresh**; nếu PBIX dùng bản sao nhúng, cần thay nguồn truy vấn thay vì chỉ chép file vào thư mục. Notebook làm việc cá nhân nằm trong `notebooks/` trên máy và không được đưa vào repository công khai.

## Giới hạn cần giữ khi trình bày khóa luận

`GDP_Vietnam_Monthly.csv` là chuỗi **nội suy Cubic Spline từ dữ liệu năm**, không phải GDP quan sát theo tháng. Các mốc GDP năm được neo vào tháng 12; tháng 12/2025 khớp quan sát năm 2025. Các tháng còn lại vẫn chỉ là giá trị nội suy. Không dùng các tháng nội suy để tính MAPE/độ chính xác như thể đó là dữ liệu thực. File quý 2026 chỉ có tốc độ tăng so với cùng kỳ, không có mức GDP để ghép thành chuỗi quy mô. Khi đánh giá mô hình, dùng chuỗi GDP quý chính thức có mức GDP hoặc tốc độ tăng GDP; không coi spline là dữ liệu thực.

World Bank phân ngành theo giá trị gia tăng nông nghiệp, công nghiệp và dịch vụ. Các giá trị ba ngành không nhất thiết cộng bằng GDP vì còn thuế sản phẩm ròng và các điều chỉnh thống kê. Dữ liệu 2026 CPI trong file là chuỗi mức chỉ số suy ra từ tỷ lệ CPI lũy kế đã công bố, không phải bản ghi mức CPI gốc PXWeb.

## Phân tích so sánh và lựa chọn mô hình

- Mọi so sánh theo tháng/quý/năm được giữ ở đúng tần suất. Ví dụ, số tăng GDP quý 2026 là tỷ lệ so cùng kỳ, không ghép với chuỗi GDP năm như thể cùng đại lượng.
- ADF thực hiện trên log GDP thực năm và sai phân log của chuỗi này. Kết quả hiện tại không bác bỏ nghiệm đơn vị ở mức GDP thực (p≈0,881), nhưng bác bỏ ở sai phân log (p≈0,0006). Đây là kiểm định trên 41 quan sát năm, nhạy với cấu trúc xu hướng và thay đổi chế độ.
- Phân rã xu hướng/chu kỳ dùng HP filter trên log GDP thực năm với λ=6,25. Thành phần chu kỳ nhạy ở hai đầu chuỗi và không phải ước tính GDP tiềm năng. Không thực hiện seasonal decomposition vì GDP thực đầu vào là dữ liệu năm, không có chu kỳ mùa vụ quan sát.
- Đánh giá GDP năm dùng expanding-window rolling-origin từ 2005–2025, với ít nhất 20 năm huấn luyện ở mỗi origin; số điểm giảm từ 21 ở chân trời một năm xuống 17 ở chân trời năm năm (các chân trời 1–5 năm lần lượt có 21, 20, 19, 18, 17 origin). Mỗi fold chỉ dùng dữ liệu có trước mốc dự báo; chuẩn hóa được fit riêng trong train, không chia ngẫu nhiên. Các cửa sổ chồng lấp nên sai số giữa origin có phụ thuộc.
- Backtest GDP năm mở rộng hiện cho Drift MAPE≈1,03%, RMSE≈4,68 tỷ USD giá cố định 2015 ở chân trời một năm; GRU≈7,17% và LSTM≈9,66%. Ở chân trời năm năm, Drift MAPE≈2,95%, xu hướng log tuyến tính≈6,43%, còn GRU/LSTM có sai số cao hơn đáng kể. Đây là kết quả ngoài mẫu trên lịch sử quan sát, không bảo đảm mô hình thắng trong tương lai. Chuỗi GDP năm vẫn chỉ có 41 quan sát; GRU/LSTM tiếp tục là mô hình thử nghiệm.
- Hệ thống bổ sung GDP thực quý quan sát từ NSDP: 64 quý giá so sánh 2010 (2010-Q1–2025-Q4) và một chuỗi giá so sánh 2020 riêng (2025-Q1–Q3, 2026-Q1–Q3). Hai năm gốc không bị ghép; GDP quý giá 2010 được đối chiếu tổng bốn quý với GDP năm cùng workbook trong 16 năm, sai lệch lớn nhất 0,001757%. Backtest quý so sánh Seasonal Naive, Seasonal Drift, xu hướng log có biến giả quý và ETS ở các chân trời 1, 4, 8, 12, 20 quý; lần lượt có 32, 29, 25, 21, 13 origin. Nhánh này thêm tần suất quý nhưng không làm chuỗi GDP năm dài hơn và không thay dự báo năm đến 2030.
- Workbook NSDP gốc, hash và dấu thời gian tải được lưu cùng snapshot dữ liệu trong `data_versions/`. Lần nạp đầu, do không có log HTTP cũ, thời gian tải được ước lượng từ thời gian sửa đổi tệp cục bộ và được gắn nhãn rõ; các lần refresh tiếp theo ghi dấu thời gian tải thực. NSDP không cung cấp vintage lịch sử theo từng ngày công bố nên hệ thống không thể tái dựng các bản sửa đổi trước ngày bắt đầu lưu snapshot.
- Tương quan IIP tăng trưởng cùng năm và GDP thực tăng trưởng 2012–2025 hiện khoảng 0,74 (n=14); tương quan IIP trễ một năm khoảng 0,16 (n=13). Đây là mô tả mẫu ngắn, không phải bằng chứng IIP dự báo hoặc gây ra GDP. IIP tháng 2026 chưa có GDP tháng quan sát để kiểm định độ trễ tháng.
- Dashboard cho phép scatter GDP thực với CPI, biến động tỷ giá, IIP trễ 0–3 năm và tăng trưởng bán lẻ thực ước tính; hiển thị Pearson, Spearman và số quan sát. CPI và tỷ giá theo tháng được quy chỉ số 100 tại tháng 1/2020 để so hình dạng chuỗi, không so hai mức tuyệt đối trên cùng đơn vị.
- Bán lẻ thực theo năm là proxy gần đúng, tính từ tăng trưởng bán lẻ danh nghĩa đã giảm lạm phát CPI chung; đây không phải chỉ số khối lượng bán lẻ chính thức. Tăng trưởng thực bán lẻ lũy kế 2026 của NSO phải được hiển thị riêng và không gán thành tăng trưởng thực riêng từng tháng.
- Chuỗi FDI năm của NSO bắt đầu năm 1991; nguồn gộp 1988–1990 được lưu thành một giai đoạn riêng. FDI lũy kế 9 tháng 2026 có định nghĩa vốn đăng ký khác với chuỗi FDI cấp phép năm, nên không nối thẳng thành một chuỗi đồng nhất.
- GRDP địa phương được ước tính bằng GRDP/người × dân số bình quân. Bảng có 63 đơn vị địa lý truyền thống và 6 vùng thống kê cho 2018–2025; số năm 2025 là ước tính, và không cộng vùng với tỉnh trong cùng phép tổng hợp.

## Cập nhật và chạy lại

1. Cài Node.js. Cài các thư viện phân tích Python bằng `python -m pip install -r requirements-analysis.txt`; môi trường API triển khai vẫn dùng `requirements.txt`.
2. CSV và tệp nguồn được nhóm theo nhà cung cấp trong `data/nso/`, `data/world_bank/`, `data/imf/`; dữ liệu kết hợp, dự báo và kiểm định nằm trong `data/derived/`. Mở `data/catalog.json` để xem đường dẫn và nguồn của từng tệp.
3. Trên Windows, chạy `./refresh_system.ps1` để tải nguồn mới rồi chạy lần lượt trích xuất, phân tích, QA, snapshot và dựng dashboard. Nếu muốn dùng workbook đã có sẵn trong `data/nso/raw/monthly/` mà không tải lại, chạy `./refresh_system.ps1 -SkipSourceDownload`.
4. Có thể chạy riêng từng bước: `node scripts/build_extended_data.mjs`, `node scripts/refresh_expanded_data.mjs`, `python scripts/extract_monthly_official.py`, `python scripts/extract_quarterly_gdp.py`, `python scripts/analyze_observed_data.py`, `python scripts/analyze_quarterly_gdp.py`, `python scripts/build_dashboard.py`.
5. `scripts/analyze_observed_data.py` gọi `scripts/snapshot_data.py` sau khi phân tích thành công. Script tạo ZIP dữ liệu chuẩn hóa theo mã nội dung; chạy lại với cùng dữ liệu sẽ giữ nguyên phiên bản thay vì tạo snapshot trùng.

Dashboard có tải các bảng đang hiển thị ra CSV/JSON; có thể chọn chân trời 1–5 năm để xem backtest và so sánh mô hình. Dải P80 được tính riêng cho từng mô hình và từng chân trời, kèm số mẫu hiệu chuẩn trong bảng dự báo. Tệp ZIP của phiên bản hiện tại mở từ mục danh mục nguồn dữ liệu.

Phân hệ GRDP hiện dùng xếp hạng và so sánh sáu vùng/63 địa phương theo năm; không vẽ bản đồ ranh giới địa lý do gói dữ liệu hiện tại chưa kèm tệp ranh giới tỉnh đáng tin cậy. Điều này tránh gán sai vị trí/địa giới cho chuỗi 63 tỉnh truyền thống.

Tệp trống trong các bảng ghép biểu thị ngoài phạm vi nguồn, kỳ chưa có số liệu hoặc phép so sánh không phù hợp; không tự điền 0. Mốc cắt dữ liệu và nguồn cụ thể xem `refresh_manifest.json` và `analysis_manifest.json`.

## Nguồn

- World Bank API: [GDP hiện hành](https://api.worldbank.org/v2/country/VNM/indicator/NY.GDP.MKTP.CD?date=1985:2026&format=json), [GDP thực cố định 2015](https://api.worldbank.org/v2/country/VNM/indicator/NY.GDP.MKTP.KD?date=1985:2026&format=json), [tăng trưởng GDP thực](https://api.worldbank.org/v2/country/VNM/indicator/NY.GDP.MKTP.KD.ZG?date=1985:2026&format=json), và các chỉ báo giá trị gia tăng ngành `NV.AGR.TOTL.CD`, `NV.IND.TOTL.CD`, `NV.SRV.TOTL.CD`.
- NSO PXWeb: [CPI tháng so với gốc 2019](https://pxweb.nso.gov.vn/pxweb/en/E%2011.%20CPI/E%2011.%20CPI__Px_E_11/E11.07.px/).
- NSO CPI tháng 9/2026: [thông cáo chính thức](https://www.nso.gov.vn/en/data-and-statistics/2026/10/consumer-price-index-gold-price-index-and-us-dollar-price-index-in-september-2026-q3-2026-and-the-nine-months-of-2026/); các mức lũy kế tháng 1–8/2026 nằm trong kho thông cáo CPI trên nso.gov.vn.
- NSO GDP quý III và 9 tháng năm 2026: [thông cáo chính thức](https://www.nso.gov.vn/du-lieu-va-so-lieu-thong-ke/2026/10/thong-cao-bao-chi-tinh-hinh-kinh-te-xa-hoi-quy-iii-va-9-thang-nam-2026/).
- NSDP, GDP Việt Nam theo năm/quý, mức thực theo giá so sánh 2010 và 2020: [bảng dữ liệu quốc gia](https://nsdp.nso.gov.vn/) · [tệp Excel gốc](https://nsdp.nso.gov.vn/GSO-chung/Tu%E1%BA%A5n%20Anh/excel%20chung/GDP_VNM.xlsx).

Ngày tải: xem `refresh_manifest.json`.

## Mở rộng dữ liệu và phân tích động lực GDP

Gói dữ liệu bổ sung lấy từ các bảng PXWeb chính thức của Cục Thống kê (NSO) và World Bank Pink Sheet. Dữ liệu gốc PXWeb ở `data/nso/raw/expanded/`, Pink Sheet ở `data/world_bank/raw/expanded/`; `source_manifest.json` ghi URL truy cập. Các bảng chuẩn hóa được đưa vào dashboard và snapshot có mã nội dung.

| Lớp dữ liệu | Tệp chuẩn hóa | Phạm vi / đơn vị | Phân tích được bổ sung |
|---|---|---|---|
| GDP theo chi tiêu | `du_lieu_gdp_theo_chi_tieu.csv` | 2005–2025; giá cố định 2010, tỷ VND | Mức và tốc độ tăng thành phần chi tiêu; tách tổng với thành phần con |
| Đóng góp vào tăng GDP | `du_lieu_dong_gop_gdp_theo_chi_tieu.csv` | 2006–2025; điểm phần trăm | Đóng góp vốn cố định, tồn kho, tiêu dùng hộ/nhà nước, cán cân hàng hóa-dịch vụ và sai số thống kê |
| GDP theo ngành, giá thực | `du_lieu_gdp_thuc_theo_nganh.csv` | 2005–2025; giá cố định 2010 | Tách tốc độ tăng ngành khỏi tỷ trọng GDP hiện hành |
| Lao động theo ngành | `du_lieu_lao_dong_theo_nganh.csv` | 2005, 2007–2025; nghìn người và % | Dịch chuyển cơ cấu việc làm nông nghiệp/công nghiệp/dịch vụ |
| Năng suất lao động | `du_lieu_nang_suat_lao_dong.csv`, `du_lieu_nang_suat_thuc_theo_khu_vuc.csv` | 2005, 2007–2025; NSO danh nghĩa và proxy thực giá 2010 | Theo dõi năng suất chính thức danh nghĩa tách biệt với proxy thực GDP/người lao động |
| Thất nghiệp | `du_lieu_that_nghiep_vung.csv` | 2010–2025; % lực lượng lao động trong độ tuổi | So sánh toàn quốc và sáu vùng, thành thị/nông thôn |
| Đầu tư | `du_lieu_dau_tu_theo_loai_hinh.csv`, `du_lieu_dau_tu_theo_nganh_thuc.csv` | 2010–2025; hiện hành và giá cố định 2010 | Cơ cấu sở hữu, tăng trưởng đầu tư thực, phân bổ vốn theo ngành |
| Tài khóa | `du_lieu_tai_khoa_ngan_sach.csv` | Thu từ 2000, chi từ 2005; tỷ VND hiện hành và % cơ cấu | Chi đầu tư phát triển/GDP và tỷ trọng trong tổng chi; tổng thu/chi |
| Tài chính | `du_lieu_tin_dung_du_no.csv`, `du_lieu_lai_suat_ngan_hang.csv` | 2015–2025; nghìn tỷ VND và %/năm | Tăng trưởng dư nợ, tỷ lệ tín dụng/GDP, lãi tiền gửi và cho vay |
| Cán cân thanh toán | `du_lieu_can_can_thanh_toan.csv` | 2018–2025; triệu USD, có tỷ lệ/GDP | Tài khoản vãng lai, hàng hóa/dịch vụ, đầu tư và cán cân tài chính |
| TFP | `du_lieu_dong_gop_tfp.csv` | Ba kỳ 5 năm 2011–2025 | So sánh đóng góp vốn, lao động, TFP và tăng trưởng TFP |
| Giá hàng hóa quốc tế | `du_lieu_gia_hang_hoa_quoc_te.csv` | Tháng, chuỗi theo phạm vi nguồn đến 2026-09; USD danh nghĩa | Dầu, than, khí châu Âu, gạo Việt Nam 5%, urê, quặng sắt và đồng |
| Bảng phân tích tích hợp | `du_lieu_so_sanh_dong_luc_gdp.csv`, `du_lieu_tuong_quan_dong_luc_gdp.csv` | Năm, 1985–2025 tùy biến số | So sánh GDP, ngành, đầu tư, lao động, CPI, ngân sách, tín dụng, cán cân và giá hàng hóa |

`docs/analysis/phan_tich_du_lieu_mo_rong.md` ghi kết quả số liệu của lần cập nhật đang có. Trong bảng GDP theo chi tiêu, đóng góp được tính là `100 × (thành phần_t − thành phần_t−1) / GDP_(t−1)`. Chỉ dùng các thành phần lá để không cộng trùng tiêu dùng cuối cùng với tiêu dùng hộ/nhà nước hoặc tổng tích lũy với vốn cố định/tồn kho. Năm 2010 được để trống đóng góp do chuỗi đổi sang giá cố định 2010; tốc độ tăng GDP chính thức của NSO vẫn được giữ. Cơ cấu đóng góp kiểm tra khớp tốc độ tăng GDP theo bảng nguồn với sai lệch tối đa khoảng 0,005 điểm phần trăm do làm tròn.

### Cách đọc kết quả và các giới hạn phương pháp

- GDP thực theo ngành là giá trị gia tăng theo giá cố định 2010. Tăng trưởng ngành là phần trăm thay đổi mức thực; không đồng nhất với tỷ trọng đóng góp điểm phần trăm vào GDP.
- Chỉ tiêu năng suất NSO trong PXWeb có đơn vị triệu VND/lao động theo mức giá của năm, vì vậy tăng trưởng trực tiếp từ chuỗi này là tăng trưởng danh nghĩa. Proxy năng suất thực được tính bằng GDP giá cố định 2010 chia số lao động nghìn người; do nhóm ngành và phạm vi đo lường có thể không khớp hoàn toàn, chỉ nên coi là chỉ báo xấp xỉ.
- Tỷ lệ chi đầu tư phát triển ngân sách/GDP và cơ cấu đầu tư theo sở hữu dùng giá hiện hành. Không gọi đây là tăng trưởng đầu tư thực; chỉ chuỗi đầu tư có giá cố định 2010 mới dùng để tính tăng trưởng thực.
- Tín dụng là dư nợ danh nghĩa cuối năm; tài khoản vãng lai thuộc cán cân thanh toán, khác cán cân xuất nhập khẩu hàng hóa. Giá hàng hóa thế giới là giá USD danh nghĩa, không phải giá nhập khẩu thực tế của Việt Nam.
- NSO gắn nhãn **ước tính** hoặc **sơ bộ** cho một số giá trị 2025. Trạng thái đó được giữ nguyên qua CSV và dashboard; các số sẽ thay đổi khi NSO hiệu chỉnh.
- Pearson/Spearman được tính trên các năm có đủ cặp số liệu; dashboard hiển thị `n` và giai đoạn từng cặp. Đây là tương quan mô tả trên mẫu ngắn, không chứng minh nhân quả và không tự động xác nhận giá trị dự báo.


Nguồn chính: [NSO – Tài khoản quốc gia và ngân sách](https://pxweb.nso.gov.vn/pxweb/en/E%2003.%20National%20Accounts%20and%20State%20budget/E%2003.%20National%20Accounts%20and%20State%20budget__Px_E_03/?tablelist=true), [NSO – Dân số và việc làm](https://pxweb.nso.gov.vn/pxweb/en/E%2002.%20Population%20and%20Employment/E%2002.%20Population%20and%20Employment__Px_E_02/?tablelist=true), [NSO – Đầu tư và xây dựng](https://pxweb.nso.gov.vn/pxweb/en/E%2004.%20Investment%20and%20construction/E%2004.%20Investment%20and%20construction__Px_E_04/?tablelist=true), [World Bank – Commodity Markets/Pink Sheet](https://www.worldbank.org/en/research/commodity-markets).

### Cập nhật các bảng mở rộng

Pipeline `refresh_system.ps1` nay tải thêm PXWeb và World Bank Pink Sheet bằng `scripts/refresh_expanded_data.mjs`, giữ bản nguồn thô, chuẩn hóa/phân tích bằng `scripts/analyze_expanded_data.py`, chạy QA, đóng snapshot mới và dựng `dashboard.html`. Với `-SkipSourceDownload`, pipeline chạy trên các tệp có sẵn trong `data/nso/raw/expanded/` và `data/world_bank/raw/expanded/`.

## GDP chi tiết theo 3 khu vực kinh tế

- `du_lieu_gdp_nganh_chi_tiet.csv` chứa 20 hoạt động kinh tế (1 nông-lâm-thủy sản, 5 công nghiệp-xây dựng, 14 dịch vụ) và dòng thuế sản phẩm để đối chiếu tổng GDP, giai đoạn 2005–2025. Nguồn gốc là [PXWeb E03.04-05](https://pxweb.nso.gov.vn/pxweb/en/E%2003.%20National%20Accounts%20and%20State%20budget/E%2003.%20National%20Accounts%20and%20State%20budget__Px_E_03/E03.04-05.px/) (giá hiện hành và tỷ trọng) cùng [PXWeb E03.06-07](https://pxweb.nso.gov.vn/pxweb/en/E%2003.%20National%20Accounts%20and%20State%20budget/E%2003.%20National%20Accounts%20and%20State%20budget__Px_E_03/E03.06-07.px/) (mức giá cố định và chỉ số tăng trưởng).
- `du_lieu_gdp_nganh_chi_tiet_2026.csv` giữ riêng số quý III và lũy kế 9 tháng 2026 từ [thông cáo NSO](https://www.nso.gov.vn/du-lieu-va-so-lieu-thong-ke/2026/10/thong-cao-bao-chi-tinh-hinh-kinh-te-xa-hoi-quy-iii-va-9-thang-nam-2026/). Đây là số ước tính giữa năm; không ghép thành GDP cả năm hay thành mức GDP danh nghĩa cho tiểu ngành.
- Dashboard có ba nút chuyển hướng và ba trang riêng cho từng khu vực. Mỗi trang so sánh quy mô/tỷ trọng GDP hiện hành, tăng trưởng GDP thực, đóng góp điểm phần trăm, thay đổi tỷ trọng 5 năm, và số công bố 2026. Danh mục nguồn nêu kỳ, trường và giới hạn của từng bộ dữ liệu.
- Tăng trưởng thực lấy từ chỉ số NSO `năm trước = 100 − 100`; tăng danh nghĩa được giữ thành cột riêng. Đóng góp GDP thực tính bằng `100 × (VAᵢ,t − VAᵢ,t−1) / GDPₜ₋₁`; bỏ năm 2010 khi mức giá có điểm đổi mốc. Ba kiểm tra đối chiếu GDP danh nghĩa, tỷ trọng 100% và tổng đóng góp thực đều đạt trong lần chạy mới.
- **Giới hạn độ sâu của nguồn:** Bảng GDP năm chỉ công bố nông-lâm-thủy sản như một nhóm gộp; không có giá trị GDP năm riêng cho trồng trọt, chăn nuôi, lâm nghiệp và thủy sản. Bảng cũng không tách GDP chế biến chế tạo thành các ngành nhỏ hơn. Dashboard chỉ hiển thị mức chi tiết NSO thực sự công bố; các bảng IIP hoặc sản lượng vật chất có thể mở rộng phân tích ngành con nhưng là chỉ số sản lượng, không thay cho GDP/giá trị tăng thêm.
- Báo cáo phân tích mới: `docs/analysis/phan_tich_gdp_chi_tiet_hoat_dong.md`. Hai CSV GDP chi tiết được thêm vào `scripts/snapshot_data.py` và phiên bản ZIP.

## Tương tác biểu đồ và cập nhật dữ liệu

- Dùng **+ / −** để phóng to hoặc thu nhỏ biểu đồ; **↺** đưa biểu đồ về mức ban đầu. Khi đã phóng, kéo biểu đồ để xem vùng khác; trên điện thoại có thể chụm hai ngón tay. Di chuột hoặc chạm vào điểm dữ liệu để xem giá trị; khi biểu đồ được chọn bằng bàn phím, dùng phím mũi tên trái/phải để đọc lần lượt các điểm.
- Dashboard kiểm tra phiên bản dữ liệu trên API Render mỗi 5 phút khi trang đang mở. Khi API công bố phiên bản mới, trang tải snapshot và vẽ lại phần đang xem mà không tải lại toàn bộ trang. Việc này phản ánh dữ liệu sau khi quy trình cập nhật nguồn hoàn tất và phát hành snapshot; không có nghĩa nguồn bên ngoài được đồng bộ tức thời ngay khi vừa thay đổi.
- Nếu API đang khởi động hoặc mất kết nối, trạng thái sẽ hiện trên thanh đầu trang và có nút **Thử lại**; dữ liệu đang xem vẫn được giữ cho đến khi snapshot mới tải thành công.

## Lưu trữ phiên bản nguồn theo thời điểm

- Pipeline lưu nguyên byte các trang thông cáo NSO tháng/quý trước khi phân tích. Mỗi nội dung được định danh bằng SHA-256 tại `data/source_vintages/nso/`; chỉ mục lưu kỳ, URL, ngày đăng nếu có, thời điểm V-MEST thực sự thu thập và loại lần ghi.
- Khi nội dung của cùng trang thay đổi, hệ thống giữ phiên bản mới thành tệp riêng, không ghi đè bản cũ. API `GET /api/v1/source-vintages` liệt kê kho; tham số `dataset`, `period` và `as_of_utc` dùng để lọc/tra cứu phiên bản đã được hệ thống quan sát trước một thời điểm. Trường `content_url` tải đúng nội dung thô đã lưu.
- Thời điểm ngày đăng của NSO không được xem là bằng chứng rằng V-MEST đã có dữ liệu vào ngày đó. Thời điểm quan sát cũ chỉ được suy ra khi SHA-256 trang tải lại khớp chính xác hash trong lineage đã ghi.
- Các trang lịch sử được nhập nền hiện có là **trạng thái đọc tại ngày backfill**, không phải bản gốc tại ngày công bố. Backfill ghi nhận 259 phiên bản trang và không có hash nào khớp lần tải cũ trong lineage hiện có. Vì vậy, các bản đã bị chỉnh sửa trước khi kho bắt đầu hoạt động không thể khôi phục; archive hỗ trợ kiểm chứng các lần thu thập mới từ ngày bắt đầu lưu trữ.
- Chỉ mục và manifest vintage được đóng gói cùng snapshot dữ liệu; tệp trang gốc được giữ riêng trong kho mã theo hash. Cơ chế này không tính lại hay thay đổi artifact dự báo/backtest hiện hành.

## API FastAPI

- `api/main.py` phục vụ toàn bộ dashboard tại một địa chỉ gốc `/`; các mục Tổng quan, EDA, ba khu vực, dữ liệu và dự báo là điều hướng bên trong cùng dashboard. REST API dùng `/api/v1/...`; Swagger UI dùng `/docs`.
- Cài dependencies một lần bằng `python -m pip install -r requirements.txt`, sau đó chạy `./run_fastapi.ps1` trong PowerShell hoặc dùng lệnh `python -m uvicorn api.main:app --host 127.0.0.1 --port 8000`.
- Mở `http://127.0.0.1:8000/` để dùng toàn bộ hệ thống; `http://127.0.0.1:8000/docs` dành cho xem/thử API.
- API có danh mục/đọc dữ liệu, phiên bản trang NSO theo thời điểm, tổng quan vĩ mô, dự báo 2030, so sánh mô hình, GRDP và truy vấn chuyên sâu ba khu vực kinh tế. Hướng dẫn chạy: `docs/guides/FASTAPI_LOCAL.md`.

## Kiểm định theo mốc lịch sử trong Training Lab

Phần kiểm định lịch sử nằm thu gọn bên trong Training Lab để dùng chung một khu vực so sánh mô hình, không tạo thêm mục điều hướng riêng.

Tạo lại artifact GDP năm trước khi phát hành phiên bản mới:

```powershell
python scripts/build_backtest_arena.py
python scripts/build_dashboard.py
```

Artifact `data/derived/forecast/backtest_arena.json` được FastAPI phục vụ qua `GET /api/v1/backtest-arena?cutoff_year=2019&horizon=3`. Script dùng GDP thực World Bank WDI (`NY.GDP.MKTP.KD`, USD cố định 2015, năm 1985–2025), kiểm định tại cutoff 2008/2019/2021 và dự báo tương lai tại `LATEST`. Xem `docs/guides/DOU_TRUONG_KIEM_DINH.md` để biết chi tiết phương pháp và giới hạn.


