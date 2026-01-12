from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
import multiprocessing
from typing import Optional
import pandas as pd
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from ftplib import FTP
from fastapi import APIRouter, Form, Request, UploadFile, File
from fastapi.responses import StreamingResponse
from pathlib import Path

router = APIRouter(prefix="/ftpCounter", tags=["ftpCounterRouter"])

# KPI formulas mapping
KPI_FORMULAS = {
    "RRC_Connection_Setup_Success_Rate[%]": "([RRC.SuccConnEstab]/[RRC.AttConnEstab])*100",
    "wireless_DropRate[%]": "([CONTEXT.AttRel.Abnormal])/([CONTEXT.AttRel.Normal]+[CONTEXT.AttRel.Abnormal])*100",
    # "E_RAB_Setup_Success_Rate[%]": "([ERAB.NbrSuccEstab]+[ERAB.EstabAddSuccNbr.sum])/([ERAB.NbrAttEstab]+[ERAB.EstabAddAttNbr.sum])*100",
    "E_RAB_Setup_Success_Rate[%]": "([ERAB.NbrSuccEstab]+[ERAB.EstabAddSuccNbr.1]+[ERAB.EstabAddSuccNbr.2]+[ERAB.EstabAddSuccNbr.3]+[ERAB.EstabAddSuccNbr.4]+[ERAB.EstabAddSuccNbr.5]+[ERAB.EstabAddSuccNbr.6]+[ERAB.EstabAddSuccNbr.7]+[ERAB.EstabAddSuccNbr.8]+[ERAB.EstabAddSuccNbr.9])/([ERAB.NbrAttEstab]+[ERAB.EstabAddAttNbr.1]+[ERAB.EstabAddAttNbr.2]+[ERAB.EstabAddAttNbr.3]+[ERAB.EstabAddAttNbr.4]+[ERAB.EstabAddAttNbr.5]+[ERAB.EstabAddAttNbr.6]+[ERAB.EstabAddAttNbr.7]+[ERAB.EstabAddAttNbr.8]+[ERAB.EstabAddAttNbr.9])*100",
    # "E_RAB_Drop_Rate[%]": "[ERAB.NbrReqRel.Abnormal]/([ERAB.NbrReqRel.Abnormal]+[ERAB.NbrReqRel.Normal])*100",
    "E_RAB_Drop_Rate[%]": "([ERAB.NbrReqRel.Abnormal.1]+[ERAB.NbrReqRel.Abnormal.2]+[ERAB.NbrReqRel.Abnormal.3]+[ERAB.NbrReqRel.Abnormal.4]+[ERAB.NbrReqRel.Abnormal.5]+[ERAB.NbrReqRel.Abnormal.6]+[ERAB.NbrReqRel.Abnormal.7]+[ERAB.NbrReqRel.Abnormal.8]+[ERAB.NbrReqRel.Abnormal.9])/([ERAB.NbrReqRel.Abnormal.1]+[ERAB.NbrReqRel.Abnormal.2]+[ERAB.NbrReqRel.Abnormal.3]+[ERAB.NbrReqRel.Abnormal.4]+[ERAB.NbrReqRel.Abnormal.5]+[ERAB.NbrReqRel.Abnormal.6]+[ERAB.NbrReqRel.Abnormal.7]+[ERAB.NbrReqRel.Abnormal.8]+[ERAB.NbrReqRel.Abnormal.9]+[ERAB.NbrReqRel.Normal.1]+[ERAB.NbrReqRel.Normal.2]+[ERAB.NbrReqRel.Normal.3]+[ERAB.NbrReqRel.Normal.4]+[ERAB.NbrReqRel.Normal.5]+[ERAB.NbrReqRel.Normal.6]+[ERAB.NbrReqRel.Normal.7]+[ERAB.NbrReqRel.Normal.8]+[ERAB.NbrReqRel.Normal.9])*100",
    # "E_RAB_Setup_Success_Rate(Volte)[%]": "([ERAB.EstabInitSuccNbr.1]+[ERAB.EstabAddSuccNbr.1])/([ERAB.EstabInitAttNbr.1]+[ERAB.EstabAddAttNbr.1])*100",
    "E_RAB_Setup_Success_Rate(Volte)[%]": "([ERAB.EstabInitSuccNbr.QCI1]+[ERAB.EstabAddSuccNbr.1])/([ERAB.EstabInitAttNbr.1]+[ERAB.EstabAddAttNbr.1])*100",
    # "DropRate[%](Volte)": "([ERAB.NbrReqRelEnb.1]-[ERAB.NbrReqRelEnb.Normal.1])/([ERAB.NbrSuccEstab.1]+[ERAB.NbrLeft.1])*100",
    "DropRate[%](Volte)": "([ERAB.NbrReqRelEnb.1]-[ERAB.NbrReqRelEnb.Normal.QCI1])/([ERAB.NbrSuccEstab.1]+[ERAB.NbrLeft.1])*100",
    "S1_Connet_Success_Rate[%]": "([S1SIG.ConnEstabSucc]/[S1SIG.ConnEstabAtt])*100",
    "UEAverContextEstSuccRate[%]": "[CONTEXT.SuccInitalSetup]/[CONTEXT.AttInitalSetup]*100",
    "cellAvailability": "[CELL.Availability]",
    "Downlink_Traffic_Volume[Gbytes]": "[PDCP.UpOctDl]/1000/1000",
    "Uplink_Traffic_Volume[Gbytes]": "[PDCP.UpOctUl]/1000/1000",
    "MaxAveActiveUserNum[PCS]": "[RRC.ConnMax]",
    "Maximum_Active_User_Number[PCS]": "[RRC.ConnMean]",
    "DL_Packet_Loss_Rate[%]": "[PDCP.NbrPktLossDl]/[PDCP.NbrPktDl]",
    "UL_Packet_Loss_Rate[%]": "[PDCP.NbrPktLossUl]/[PDCP.NbrPktUl]",
    "Average_Uplink_PRB_Utilization_Rate[%]": "[RRU.DtchPrbAssnUl]/[RRU.PuschPrbTot]*100",
    "Average_Downlink_PRB_Utilization_Rate[%]": "[RRU.DtchPrbAssnDl]/[RRU.PdschPrbTot]*100",
    "AverSuccRate_X2_HO[%]": "[HO.SuccOutInterEnbX2]/[HO.AttOutInterEnbX2]*100",
    "AverSuccRate_S1_HO[%]": "[HO.SuccOutInterEnbS1]/[HO.AttOutInterEnbS1]*100",
    "AverSuccRate_Intra_Frequency_HO[%]": "[HO.IntraFreqOutSucc]/[HO.IntraFreqOutAtt]*100",
    "AverSuccRate_Inter_Frequency_HO[%]": "[HO.InterFreqOutSucc]/[HO.InterFreqOutAtt]*100",
    "AverMiniCellRSSI[dBm]": "[RRU.RSSIMin.Path_1]+[RRU.RSSIMin.Path_2]/2",
    "AverMaxCellRSSI[dBm]": "[RRU.RSSIMax.Path_1]+[RRU.RSSIMax.Path_2]/2",
    "Uplink_Average_RSSI[dBm]": "[RRU.RSSI.Path_1]+[RRU.RSSI.Path_2]/2",
    "KPI_VoLTE_Traffic[ms]": "[ERAB.SessionTime.Volte]"
}

# Unique color mapping for each KPI - ensures consistent color per KPI
# Professional color palette optimized for business charts and reports
KPI_COLORS = {
    "RRC_Connection_Setup_Success_Rate[%]": "2E75B6",  # Professional Blue
    "wireless_DropRate[%]": "C55A11",  # Professional Orange
    "E_RAB_Setup_Success_Rate[%]": "70AD47",  # Professional Green
    "E_RAB_Drop_Rate[%]": "FFC000",  # Professional Gold
    "E_RAB_Setup_Success_Rate(Volte)[%]": "5B9BD5",  # Light Blue
    "DropRate[%](Volte)": "ED7D31",  # Soft Orange
    "S1_Connet_Success_Rate[%]": "A5A5A5",  # Professional Gray
    "UEAverContextEstSuccRate[%]": "264478",  # Dark Blue
    "cellAvailability": "548235",  # Forest Green
    "Downlink_Traffic_Volume[Gbytes]": "9E480E",  # Brown
    "Uplink_Traffic_Volume[Gbytes]": "636363",  # Charcoal Gray
    "MaxAveActiveUserNum[PCS]": "7030A0",  # Professional Purple
    "Maximum_Active_User_Number[PCS]": "44546A",  # Slate Blue
    "DL_Packet_Loss_Rate[%]": "FF6B6B",  # Soft Red
    "UL_Packet_Loss_Rate[%]": "4ECDC4",  # Teal
    "Average_Uplink_PRB_Utilization_Rate[%]": "95B3D7",  # Sky Blue
    "Average_Downlink_PRB_Utilization_Rate[%]": "B7DEE8",  # Powder Blue
    "AverSuccRate_X2_HO[%]": "C4BD97",  # Tan
    "AverSuccRate_S1_HO[%]": "8497B0",  # Steel Blue
    "AverSuccRate_Intra_Frequency_HO[%]": "CCC0DA",  # Lavender
    "AverSuccRate_Inter_Frequency_HO[%]": "948A54",  # Olive
    "AverMiniCellRSSI[dBm]": "00B0F0",  # Cyan
    "AverMaxCellRSSI[dBm]": "D99694",  # Dusty Rose
    "Uplink_Average_RSSI[dBm]": "92D050",  # Lime
    "KPI_VoLTE_Traffic[ms]": "8064A2"  # Plum
}


def calculate_kpi(df: pd.DataFrame, formula: str) -> pd.Series:
    """Calculate KPI values based on formula"""
    # Replace column references [ColumnName] with df['ColumnName']
    import re
    
    # Find all column references in brackets
    columns = re.findall(r'\[([^\]]+)\]', formula)
    
    # Check for missing columns
    missing_cols = [col for col in columns if col not in df.columns]
    if missing_cols:
        # Return series with missing column message
        return pd.Series([f"Column missing: {', '.join(missing_cols)}"] * len(df))
    
    # Replace brackets with pandas column access and handle empty values
    eval_formula = formula
    for col in columns:
        # Replace empty strings and None with 0
        eval_formula = eval_formula.replace(f'[{col}]', f'df["{col}"].replace("", 0).fillna(0)')
    
    try:
        # Evaluate the formula
        result = eval(eval_formula)
        # Replace empty results with 0
        if isinstance(result, pd.Series):
            result = result.replace("", 0).fillna(0)
        return result
    except Exception as e:
        # Return error message series if calculation fails
        return pd.Series([f"Calculation error: {str(e)}"] * len(df))


@router.post("/generateKpiReport")
async def generate_kpi_report(
    request: Request,
    startDate: Optional[datetime] = Form(None),
    endDate: Optional[datetime] = Form(None),
    serial_number: Optional[str] = Form(None),
    kpi_list: Optional[list[str]] = Form(None),
    return_type: Optional[str] = Form(None),
    folder_path: Optional[str] = Form(None),
    save_to_directory: Optional[str] = Form(None),
    use_ftp: Optional[bool] = Form(False),
    ftp_host: Optional[str] = Form(None),
    ftp_username: Optional[str] = Form(None),
    ftp_password: Optional[str] = Form(None),
    ftp_port: Optional[int] = Form(21),
    ftp_directory: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None)
):
    ftp = None
    try:
        # Determine source: XML folder, FTP, or uploaded file
        if folder_path or use_ftp:
            # Read from XML files (local folder or FTP)
            all_dataframes = []
            failed_files = []
            
            if use_ftp and ftp_host and ftp_username and ftp_password:
                # Connect to FTP server
                ftp = connect_to_ftp(ftp_host, ftp_username, ftp_password, ftp_port)
                
                # Navigate to directory (skip if root directory)
                if ftp_directory and ftp_directory.strip() and ftp_directory.strip() != "/":
                    ftp.cwd(ftp_directory)
                
                # List all XML files in the directory
                all_files = ftp.nlst()
                xml_files = [f for f in all_files if f.lower().endswith('.xml')]
                
                # Filter and process XML files
                files_to_download = []
                for xml_filename in xml_files:
                    file_info = parse_filename(xml_filename)
                    
                    if not file_info:
                        files_to_download.append((xml_filename, None))
                        continue
                    
                    # Apply filters
                    if startDate and file_info['start_datetime'] < startDate.replace(tzinfo=None):
                        continue
                    if endDate and file_info['start_datetime'] > endDate.replace(tzinfo=None):
                        continue
                    if serial_number and file_info['serial_number'] != serial_number:
                        continue
                    
                    files_to_download.append((xml_filename, file_info))
                
                if not files_to_download:
                    ftp.quit()
                    return {
                        "status": "error",
                        "message": f"No XML files matched the filter criteria. Found {len(xml_files)} XML files total."
                    }
                
                # Download and process files
                for xml_filename, file_info in files_to_download:
                    try:
                        xml_data = io.BytesIO()
                        ftp.retrbinary(f'RETR {xml_filename}', xml_data.write)
                        xml_data.seek(0)
                        xml_content = xml_data.read()
                        
                        if len(xml_content) == 0:
                            failed_files.append(f"{xml_filename} (empty file)")
                            continue
                        
                        df_temp = parse_xml_file(xml_content)
                        
                        if not df_temp.empty and file_info and file_info.get('serial_number'):
                            df_temp['serial_number'] = file_info['serial_number']
                        
                        if not df_temp.empty:
                            all_dataframes.append(df_temp)
                    except Exception as e:
                        failed_files.append(f"{xml_filename}: {str(e)}")
                        continue
                
                ftp.quit()
                ftp = None
                
            elif folder_path:
                # Read from local folder
                dir_path = Path(folder_path)
                if not dir_path.exists() or not dir_path.is_dir():
                    return {"status": "error", "message": f"Directory not found: {folder_path}"}
                
                xml_files = list(dir_path.glob("*.xml"))
                
                if not xml_files:
                    return {"status": "error", "message": f"No XML files found in directory: {folder_path}"}
                
                # Filter XML files by parsing filenames
                files_to_process = []
                for xml_file in xml_files:
                    file_info = parse_filename(xml_file.name)
                    
                    if not file_info:
                        files_to_process.append((xml_file, None))
                        continue
                    
                    # Apply filters
                    if startDate and file_info['start_datetime'] < startDate.replace(tzinfo=None):
                        continue
                    if endDate and file_info['start_datetime'] > endDate.replace(tzinfo=None):
                        continue
                    if serial_number and file_info['serial_number'] != serial_number:
                        continue
                    
                    files_to_process.append((xml_file, file_info))
                
                if not files_to_process:
                    return {
                        "status": "error",
                        "message": f"No XML files matched the filter criteria. Found {len(xml_files)} XML files total."
                    }
                
                # Read and parse filtered XML files using parallel processing
                total_files = len(files_to_process)
                print(f"Processing {total_files} XML files in parallel...")
                
                # Use parallel processing for large datasets
                if total_files > 10:  # Use parallel processing if more than 10 files
                    # Determine number of workers (use 75% of CPU cores)
                    num_workers = max(1, int(multiprocessing.cpu_count() * 0.75))
                    print(f"Using {num_workers} parallel workers")
                    
                    # Extract file paths for parallel processing
                    file_paths = [str(xml_file) for xml_file, _ in files_to_process]
                    
                    # Process files in parallel
                    with ProcessPoolExecutor(max_workers=num_workers) as executor:
                        futures = {executor.submit(process_xml_file_wrapper, fp): fp for fp in file_paths}
                        
                        processed_count = 0
                        for future in as_completed(futures):
                            df_temp, error = future.result()
                            processed_count += 1
                            
                            # Print progress every 100 files
                            if processed_count % 100 == 0:
                                print(f"Processed {processed_count}/{total_files} files ({processed_count*100//total_files}%)")
                            
                            if df_temp is not None:
                                all_dataframes.append(df_temp)
                            elif error:
                                failed_files.append(error)
                else:
                    # Sequential processing for small datasets
                    for xml_file, file_info in files_to_process:
                        try:
                            with open(xml_file, 'rb') as f:
                                xml_content = f.read()
                                df_temp = parse_xml_file(xml_content)
                                
                                if not df_temp.empty and file_info and file_info.get('serial_number'):
                                    df_temp['serial_number'] = file_info['serial_number']
                                
                                if not df_temp.empty:
                                    all_dataframes.append(df_temp)
                        except Exception as e:
                            failed_files.append(f"{xml_file.name}: {str(e)}")
                            continue
                
                print(f"Completed processing {total_files} files. Successfully parsed: {len(all_dataframes)}")
            
            if not all_dataframes:
                return {"status": "error", "message": "No data could be extracted from XML files", "failed_files": failed_files}
            
            # Combine all DataFrames efficiently for large datasets
            print(f"Combining {len(all_dataframes)} dataframes...")
            
            # For very large datasets, use copy=False to save memory
            if len(all_dataframes) > 1000:
                # Process in chunks to avoid memory issues
                chunk_size = 1000
                combined_chunks = []
                for i in range(0, len(all_dataframes), chunk_size):
                    chunk = all_dataframes[i:i + chunk_size]
                    combined_chunks.append(pd.concat(chunk, ignore_index=True, copy=False))
                    print(f"Combined chunk {i//chunk_size + 1}/{(len(all_dataframes)-1)//chunk_size + 1}")
                df = pd.concat(combined_chunks, ignore_index=True, copy=False)
            else:
                df = pd.concat(all_dataframes, ignore_index=True, copy=False)
            
            # Clear memory
            all_dataframes.clear()
            print(f"Combined into single dataframe with {len(df)} rows and {len(df.columns)} columns")
            
            # Sort by time
            if '_time' in df.columns:
                print("Sorting by time...")
                df = df.sort_values('_time').reset_index(drop=True)
        
        elif file:
            # Read the uploaded file
            contents = await file.read()
            
            # Detect file type and read accordingly
            file_extension = file.filename.lower().split('.')[-1] if file.filename else ''
            
            if file_extension == 'csv':
                # Read CSV file
                df = pd.read_csv(io.BytesIO(contents))
            elif file_extension in ['xlsx', 'xls']:
                # Read Excel file
                df = pd.read_excel(io.BytesIO(contents), engine='openpyxl')
            elif file_extension == 'ods':
                # Read ODS file
                df = pd.read_excel(io.BytesIO(contents), engine='odf')
            else:
                return {"status": "error", "message": f"Unsupported file format: {file_extension}. Please upload CSV, Excel (.xlsx, .xls), or ODS files."}
        else:
            return {"status": "error", "message": "Please provide either a file upload, folder_path, or FTP connection details."}
        
        # Preserve original row order
        df = df.reset_index(drop=True)
        
        # Filter by date if startDate and endDate are provided (for non-XML sources)
        if '_time' in df.columns and (startDate or endDate) and not (folder_path or use_ftp):
            # Convert _time column to datetime
            df['_time'] = pd.to_datetime(df['_time'], errors='coerce')
            
            # Apply date filters
            if startDate:
                df = df[df['_time'] >= pd.Timestamp(startDate)]
            if endDate:
                df = df[df['_time'] <= pd.Timestamp(endDate)]
            
            # Reset index after filtering to maintain sequential order
            df = df.reset_index(drop=True)
        
        # If kpi_list is provided, calculate only those KPIs, otherwise calculate all
        kpis_to_calculate = kpi_list if kpi_list else list(KPI_FORMULAS.keys())
        
        # Ensure serial_number appears before _time if both exist
        current_cols = df.columns.tolist()
        if 'serial_number' in current_cols and '_time' in current_cols:
            serial_idx = current_cols.index('serial_number')
            time_idx = current_cols.index('_time')
            
            # Only reorder if serial_number comes after _time
            if serial_idx > time_idx:
                current_cols.remove('serial_number')
                current_cols.insert(time_idx, 'serial_number')
                df = df[current_cols]
        
        # Store original column order
        original_columns = df.columns.tolist()
        
        # Calculate each KPI and add as a new column
        print(f"Calculating {len(kpis_to_calculate)} KPIs...")
        for kpi_name in kpis_to_calculate:
            if kpi_name in KPI_FORMULAS:
                formula = KPI_FORMULAS[kpi_name]
                df[kpi_name] = calculate_kpi(df, formula)
        print("KPI calculation completed")
        
        # Reorder columns: original columns first, then KPI columns in order
        kpi_columns = [kpi for kpi in kpis_to_calculate if kpi in df.columns]
        df = df[original_columns + kpi_columns]
        
        # Convert all datetime columns to string to preserve time
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col].apply(lambda x: x.strftime('%Y-%m-%d %H:%M:%S') if pd.notna(x) else None)
        
        # Convert DataFrame to list of dictionaries
        data_list = df.to_dict(orient='records')
        
        # Check if file download is requested
        if return_type and return_type.lower() in ["csv", "excel"]:
            # Prepare output
            output = io.BytesIO()
            
            # Recommend CSV for very large datasets (>100k rows)
            if return_type.lower() == "excel" and len(df) > 100000:
                print(f"WARNING: Dataset has {len(df)} rows. Excel export may be slow. Consider using CSV format.")
            
            # Determine output format
            if return_type.lower() == "excel":
                print(f"Generating Excel file with {len(df)} rows...")
                
                # For large datasets, use xlsxwriter for better performance
                if len(df) > 50000:
                    # Use xlsxwriter for large datasets (faster than openpyxl)
                    import xlsxwriter
                    
                    wb = xlsxwriter.Workbook(output, {'in_memory': True})
                    ws = wb.add_worksheet('KPI Data')
                    
                    # Define header formats
                    bold_format = wb.add_format({'bold': True})
                    header_formats = {}
                    for kpi_name, color in KPI_COLORS.items():
                        header_formats[kpi_name] = wb.add_format({
                            'bold': True,
                            'bg_color': '#' + color,
                            'font_color': '#FFFFFF'
                        })
                    
                    # Write headers
                    headers = df.columns.tolist()
                    for col_idx, header in enumerate(headers):
                        if header in KPI_COLORS:
                            ws.write(0, col_idx, header, header_formats[header])
                        else:
                            ws.write(0, col_idx, header, bold_format)
                    
                    # Write data in chunks for better performance
                    chunk_size = 10000
                    for chunk_start in range(0, len(df), chunk_size):
                        chunk_end = min(chunk_start + chunk_size, len(df))
                        for row_idx in range(chunk_start, chunk_end):
                            for col_idx, value in enumerate(df.iloc[row_idx]):
                                ws.write(row_idx + 1, col_idx, value)
                        if chunk_end % 10000 == 0:
                            print(f"Written {chunk_end}/{len(df)} rows to Excel")
                    
                    wb.close()
                else:
                    # Use openpyxl for smaller datasets (has better formatting options)
                    from openpyxl import Workbook
                    from openpyxl.styles import PatternFill, Font
                    
                    wb = Workbook()
                    ws = wb.active
                    if ws is not None:
                        ws.title = "KPI Data"
                        
                        # Write headers with color formatting
                        headers = df.columns.tolist()
                        for col_idx, header in enumerate(headers, start=1):
                            cell = ws.cell(row=1, column=col_idx, value=header)
                            # Apply color to KPI column headers
                            if header in KPI_COLORS:
                                cell.fill = PatternFill(start_color=KPI_COLORS[header], end_color=KPI_COLORS[header], fill_type="solid")
                                cell.font = Font(bold=True, color="FFFFFF")  # White text for better contrast
                            else:
                                cell.font = Font(bold=True)  # Just bold for non-KPI columns
                        
                        # Write data
                        for row_idx, row_data in enumerate(df.values, start=2):
                            for col_idx, value in enumerate(row_data, start=1):
                                ws.cell(row=row_idx, column=col_idx, value=value)
                    
                    wb.save(output)
                
                print("Excel file generation completed")
                media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                filename = "kpi_report.xlsx"
            else:
                print(f"Generating CSV file with {len(df)} rows...")
                df.to_csv(output, index=False)
                print("CSV file generation completed")
                media_type = "text/csv"
                filename = "kpi_report.csv"
            
            output.seek(0)
            
            # Get file size for Content-Length header
            file_size = output.getbuffer().nbytes
            print(f"File size: {file_size / (1024*1024):.2f} MB")
            
            # Check if user wants to save to local directory
            if save_to_directory:
                try:
                    # Create directory if it doesn't exist
                    save_dir = Path(save_to_directory)
                    save_dir.mkdir(parents=True, exist_ok=True)
                    
                    # Generate unique filename with timestamp
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    if return_type.lower() == "excel":
                        save_filename = f"kpi_report_{timestamp}.xlsx"
                    else:
                        save_filename = f"kpi_report_{timestamp}.csv"
                    
                    save_path = save_dir / save_filename
                    
                    # Write file to disk
                    with open(save_path, 'wb') as f:
                        f.write(output.getvalue())
                    
                    print(f"File saved successfully to: {save_path}")
                    
                    # Return success response with file path
                    return {
                        "status": "success",
                        "message": "File saved successfully",
                        "file_path": str(save_path),
                        "file_size_mb": round(file_size / (1024*1024), 2),
                        "total_rows": len(df),
                        "kpis_calculated": kpis_to_calculate
                    }
                except Exception as e:
                    return {
                        "status": "error",
                        "message": f"Failed to save file to directory: {str(e)}"
                    }
            
            # Return file as download
            return StreamingResponse(
                output,
                media_type=media_type,
                headers={
                    "Content-Disposition": f"attachment; filename={filename}",
                    "Content-Length": str(file_size),
                    "Cache-Control": "no-cache"
                }
            )
        else:
            # Return JSON with list
            return {
                "status": "success",
                "data": data_list,
                "total_rows": len(data_list),
                "kpis_calculated": kpis_to_calculate
            }
        
    except Exception as e:
        if ftp:
            try:
                ftp.quit()
            except:
                pass
        return {"status": "error", "message": str(e)}


# Aggregation rules for KPIs - defines how to aggregate columns used in each KPI
COUNTER_AGGREGATION = {
    "RRC.SuccConnEstab": "sum",
    "RRC.AttConnEstab": "sum",
    "CONTEXT.AttRel.Abnormal": "sum",
    "CONTEXT.AttRel.Normal": "sum",
    "ERAB.NbrSuccEstab": "sum",
    "ERAB.EstabAddSuccNbr.1": "sum",
    "ERAB.EstabAddSuccNbr.2": "sum",
    "ERAB.EstabAddSuccNbr.3": "sum",
    "ERAB.EstabAddSuccNbr.4": "sum",
    "ERAB.EstabAddSuccNbr.5": "sum",
    "ERAB.EstabAddSuccNbr.6": "sum",
    "ERAB.EstabAddSuccNbr.7": "sum",
    "ERAB.EstabAddSuccNbr.8": "sum",
    "ERAB.EstabAddSuccNbr.9": "sum",
    "ERAB.NbrAttEstab": "sum",
    "ERAB.EstabAddAttNbr.1": "sum",
    "ERAB.EstabAddAttNbr.2": "sum",
    "ERAB.EstabAddAttNbr.3": "sum",
    "ERAB.EstabAddAttNbr.4": "sum",
    "ERAB.EstabAddAttNbr.5": "sum",
    "ERAB.EstabAddAttNbr.6": "sum",
    "ERAB.EstabAddAttNbr.7": "sum",
    "ERAB.EstabAddAttNbr.8": "sum",
    "ERAB.EstabAddAttNbr.9": "sum",
    "ERAB.NbrReqRel.Abnormal.1": "sum",
    "ERAB.NbrReqRel.Abnormal.2": "sum",
    "ERAB.NbrReqRel.Abnormal.3": "sum",
    "ERAB.NbrReqRel.Abnormal.4": "sum",
    "ERAB.NbrReqRel.Abnormal.5": "sum",
    "ERAB.NbrReqRel.Abnormal.6": "sum",
    "ERAB.NbrReqRel.Abnormal.7": "sum",
    "ERAB.NbrReqRel.Abnormal.8": "sum",
    "ERAB.NbrReqRel.Abnormal.9": "sum",
    "ERAB.NbrReqRel.Normal.1": "sum",
    "ERAB.NbrReqRel.Normal.2": "sum",
    "ERAB.NbrReqRel.Normal.3": "sum",
    "ERAB.NbrReqRel.Normal.4": "sum",
    "ERAB.NbrReqRel.Normal.5": "sum",
    "ERAB.NbrReqRel.Normal.6": "sum",
    "ERAB.NbrReqRel.Normal.7": "sum",
    "ERAB.NbrReqRel.Normal.8": "sum",
    "ERAB.NbrReqRel.Normal.9": "sum",
    "ERAB.EstabInitSuccNbr.QCI1": "sum",
    "ERAB.EstabInitAttNbr.1": "sum",
    "ERAB.EstabAddAttNbr.1": "sum",
    "ERAB.NbrReqRelEnb.1": "sum",
    "ERAB.NbrReqRelEnb.Normal.QCI1": "sum",
    "ERAB.NbrSuccEstab.1": "sum",
    "ERAB.NbrLeft.1": "sum",
    "S1SIG.ConnEstabSucc": "sum",
    "S1SIG.ConnEstabAtt": "sum",
    "CONTEXT.SuccInitalSetup": "sum",
    "CONTEXT.AttInitalSetup": "sum",
    "CELL.Availability": "weighted_avg",
    "PDCP.UpOctDl": "sum",
    "PDCP.UpOctUl": "sum",
    "RRC.ConnMax": "max",
    "RRC.ConnMean": "mean",
    "PDCP.NbrPktLossDl": "sum",
    "PDCP.NbrPktDl": "sum",
    "PDCP.NbrPktLossUl": "sum",
    "PDCP.NbrPktUl": "sum",
    "RRU.DtchPrbAssnUl": "sum",
    "RRU.PuschPrbTot": "sum",
    "RRU.DtchPrbAssnDl": "sum",
    "RRU.PdschPrbTot": "sum",
    "HO.SuccOutInterEnbX2": "sum",
    "HO.AttOutInterEnbX2": "sum",
    "HO.SuccOutInterEnbS1": "sum",
    "HO.AttOutInterEnbS1": "sum",
    "HO.IntraFreqOutSucc": "sum",
    "HO.IntraFreqOutAtt": "sum",
    "HO.InterFreqOutSucc": "sum",
    "HO.InterFreqOutAtt": "sum",
    "RRU.RSSIMin.Path_1": "min",
    "RRU.RSSIMin.Path_2": "min",
    "RRU.RSSIMax.Path_1": "max",
    "RRU.RSSIMax.Path_2": "max",
    "RRU.RSSI.Path_1": "sum",
    "RRU.RSSI.Path_2": "sum",
    "ERAB.SessionTime.Volte": "sum"
}


def get_column_aggregation_rules(kpi_list: list[str]) -> dict:
    """Build column aggregation dictionary based on KPIs to calculate"""
    import re
    column_agg = {}
    
    for kpi_name in kpi_list:
        if kpi_name in KPI_FORMULAS:
            formula = KPI_FORMULAS[kpi_name]
            # Extract column names from formula
            columns = re.findall(r'\[([^\]]+)\]', formula)
            
            # Apply aggregation method based on counter rules for each column
            for col in columns:
                # Get aggregation method for this counter (default to sum)
                agg_method = COUNTER_AGGREGATION.get(col, "sum")
                
                if col not in column_agg:
                    column_agg[col] = agg_method
                elif column_agg[col] != agg_method:
                    # If column is used in multiple contexts with different aggregations,
                    # prioritize in order: weighted_avg > max > mean > min > sum
                    priority = {"weighted_avg": 5, "max": 4, "mean": 3, "min": 2, "sum": 1}
                    if priority.get(agg_method, 1) > priority.get(column_agg[col], 1):
                        column_agg[col] = agg_method
    
    return column_agg


def aggregate_dataframe_by_interval(df: pd.DataFrame, interval: str, kpi_list: list[str]) -> pd.DataFrame:
    """Aggregate DataFrame by hierarchical groups and time interval"""
    if '_time' not in df.columns:
        raise ValueError("_time column is required for interval aggregation")
    
    # Convert _time to datetime if not already
    df = df.copy()
    df['_time'] = pd.to_datetime(df['_time'], errors='coerce')
    
    # Remove timezone information if present to avoid tz-aware/tz-naive conflicts
    if df['_time'].dt.tz is not None:
        df['_time'] = df['_time'].dt.tz_localize(None)
    
    # Determine the grouping frequency
    if interval == "1 hour":
        df['_time_group'] = df['_time'].dt.floor('h')  # type: ignore
        df['_time_end'] = df['_time_group'] + pd.Timedelta(hours=1)
        interval_minutes = 60
    elif interval == "1 day":
        df['_time_group'] = df['_time'].dt.floor('D')  # type: ignore
        df['_time_end'] = df['_time_group'] + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
        interval_minutes = 1440  # 24 hours * 60 minutes
    elif interval == "7 days":
        df['_time_group'] = df['_time'].dt.to_period('W').dt.start_time  # type: ignore
        df['_time_end'] = df['_time_group'] + pd.Timedelta(days=7) - pd.Timedelta(seconds=1)
        interval_minutes = 10080  # 7 days * 24 hours * 60 minutes
    else:
        raise ValueError(f"Invalid interval: {interval}. Must be '1 hour', '1 day', or '7 days'")
    
    # Calculate duration for each measurement (time until next measurement)
    # Sort by time to ensure correct duration calculation
    df = df.sort_values('_time').reset_index(drop=True)
    
    # Identify numeric columns to aggregate
    numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
    
    # Define hierarchical grouping columns
    hierarchy_cols = []
    if 'Division' in df.columns:
        hierarchy_cols.append('Division')
    if 'District' in df.columns:
        hierarchy_cols.append('District')
    if 'Town' in df.columns:
        hierarchy_cols.append('Town')
    if 'serial' in df.columns:
        hierarchy_cols.append('serial') 
    if 'siteId' in df.columns:
        hierarchy_cols.append('siteId')
    if 'cellId' in df.columns:
        hierarchy_cols.append('cellId')  
    
    # Calculate duration in minutes for each measurement
    # Group by hierarchy to calculate duration within each group
    def calculate_duration(group):
        """Calculate duration for each measurement within a time interval group"""
        group = group.sort_values('_time').reset_index(drop=True)
        durations = []
        
        for i in range(len(group)):
            if i < len(group) - 1:
                # Duration until next measurement
                duration = (group.loc[i + 1, '_time'] - group.loc[i, '_time']).total_seconds() / 60
            else:
                # Last measurement: duration until end of interval
                duration = (group.loc[i, '_time_end'] - group.loc[i, '_time']).total_seconds() / 60
            
            # Ensure duration is positive and reasonable
            if duration <= 0:
                duration = 15  # Default to 15 minutes if invalid
            
            durations.append(duration)
        
        group['_duration_minutes'] = durations
        return group
    
    # Apply duration calculation grouped by hierarchy and time interval
    if hierarchy_cols:
        df = df.groupby(hierarchy_cols + ['_time_group'], group_keys=False).apply(calculate_duration).reset_index(drop=True)
    else:
        df = df.groupby(['_time_group'], group_keys=False).apply(calculate_duration).reset_index(drop=True)
    
    # Exclude hierarchy columns from numeric_cols (can't aggregate what we're grouping by)
    numeric_cols = [col for col in numeric_cols if col not in hierarchy_cols]
    
    # Remove _duration_minutes from numeric_cols if present
    if '_duration_minutes' in numeric_cols:
        numeric_cols.remove('_duration_minutes')
    
    # Create grouping columns: hierarchy + time
    group_cols = hierarchy_cols + ['_time_group']
    
    # Group by hierarchy and time
    grouped = df.groupby(group_cols, as_index=False)
    
    # Get column aggregation rules based on KPIs
    column_agg_rules = get_column_aggregation_rules(kpi_list)
    
    # Separate columns by aggregation type
    weighted_avg_cols = [col for col in numeric_cols if col in column_agg_rules and column_agg_rules[col] == 'weighted_avg']
    other_cols = [col for col in numeric_cols if col not in weighted_avg_cols]
    
    # Build aggregation dictionary for non-weighted columns
    agg_dict = {}
    for col in other_cols:
        if col in column_agg_rules:
            agg_dict[col] = column_agg_rules[col]
        else:
            agg_dict[col] = 'sum'  # Default to sum
    
    # Perform aggregation for non-weighted columns
    if hierarchy_cols:
        agg_df = df.groupby(group_cols)[other_cols].agg(agg_dict).reset_index() if other_cols else df[group_cols].drop_duplicates().reset_index(drop=True)
    else:
        agg_df = df.groupby(['_time_group'])[other_cols].agg(agg_dict).reset_index() if other_cols else df[['_time_group']].drop_duplicates().reset_index(drop=True)
    
    # Calculate weighted averages separately
    for col in weighted_avg_cols:
        def weighted_avg_for_col(group):
            """Calculate time-weighted average: sum(value × duration) / sum(duration)"""
            values = group[col].values
            durations = group['_duration_minutes'].values
            
            total_weighted = (values * durations).sum()
            total_duration = durations.sum()
            
            if total_duration > 0:
                return total_weighted / total_duration
            else:
                return values.mean()  # Fallback to simple mean
        
        # Apply weighted average to each group
        if hierarchy_cols:
            weighted_results = df.groupby(group_cols).apply(weighted_avg_for_col).reset_index(name=col)
        else:
            weighted_results = df.groupby(['_time_group']).apply(weighted_avg_for_col).reset_index(name=col)
        
        # Merge with main aggregated dataframe
        agg_df = agg_df.merge(weighted_results, on=group_cols if hierarchy_cols else ['_time_group'], how='left')
    
    # Format time column
    if interval == "1 hour":
        agg_df['_time'] = agg_df['_time_group'].apply(
            lambda x: x.strftime('%d/%m/%Y %H:%M')
        )
    elif interval == "1 day":
        agg_df['_time'] = agg_df['_time_group'].apply(
            lambda x: x.strftime('%d/%m/%Y')
        )
    elif interval == "7 days":
        agg_df['_time'] = agg_df['_time_group'].apply(
            lambda x: f"{x.strftime('%m/%Y')} Week {x.isocalendar()[1]}"
        )
    
    # Remove _time_group column
    agg_df = agg_df.drop(columns=['_time_group'])
    
    # Reorder columns: hierarchy columns first, then time, then numeric columns
    # Get current columns from the DataFrame
    current_cols = agg_df.columns.tolist()
    
    # Build ordered list of columns using a list to preserve order
    ordered_cols = []
    seen = set()  # Track columns we've already added
    
    # Add hierarchy columns in order if they exist in the DataFrame
    for col in hierarchy_cols:
        if col in current_cols and col not in seen:
            ordered_cols.append(col)
            seen.add(col)
    
    # Add time column if it exists
    if '_time' in current_cols and '_time' not in seen:
        ordered_cols.append('_time')
        seen.add('_time')
    
    # Add remaining columns that haven't been added yet
    for col in current_cols:
        if col not in seen:
            ordered_cols.append(col)
            seen.add(col)
    
    # Reorder the dataframe using the ordered column list
    agg_df = agg_df[ordered_cols]
    
    # Sort by _time column if it exists
    if '_time' in agg_df.columns:
        # Convert _time to datetime for proper sorting
        agg_df['_time_sort'] = pd.to_datetime(agg_df['_time'], format='%d/%m/%Y %H:%M', errors='coerce')
        if agg_df['_time_sort'].isna().all():
            agg_df['_time_sort'] = pd.to_datetime(agg_df['_time'], format='%d/%m/%Y', errors='coerce')
        agg_df = agg_df.sort_values('_time_sort')
        agg_df = agg_df.drop(columns=['_time_sort'])
        agg_df = agg_df.reset_index(drop=True)
    
    return agg_df


def calculate_kpi_aggregated(df: pd.DataFrame, formula: str, kpi_name: str) -> pd.Series:
    """Calculate KPI values on aggregated data"""
    import re
    
    # Find all column references in brackets
    columns = re.findall(r'\[([^\]]+)\]', formula)
    
    # Check for missing columns
    missing_cols = [col for col in columns if col not in df.columns]
    if missing_cols:
        return pd.Series([f"Column missing: {', '.join(missing_cols)}"] * len(df))
    
    # Replace brackets with pandas column access and handle empty values
    eval_formula = formula
    for col in columns:
        eval_formula = eval_formula.replace(f'[{col}]', f'df["{col}"].replace("", 0).fillna(0)')
    
    try:
        # Evaluate the formula
        result = eval(eval_formula)
        if isinstance(result, pd.Series):
            result = result.replace("", 0).fillna(0)
        return result
    except Exception as e:
        return pd.Series([f"Calculation error: {str(e)}"] * len(df))


def parse_filename(filename: str) -> Optional[dict]:
    """
    Parse XML filename to extract date, time, and serial number
    Example: A20250717.1055--600-1100--600_2C7AF4.00103000327.xml
    Returns: {
        'start_datetime': datetime object,
        'end_time': '1100',
        'serial_number': '00103000327'
    }
    """
    try:
        # Remove .xml extension and the 'A' prefix
        name = filename.replace('.xml', '').replace('A', '', 1)
        
        # Pattern: 20250717.1055--600-1100--600_2C7AF4.00103000327
        # Split by underscore to get date part and serial part
        parts = name.split('_')
        
        if len(parts) < 2:
            return None
        
        # Extract date and times from first part: 20250717.1055--600-1100--600
        date_time_part = parts[0]
        
        # Extract serial number from last part: 2C7AF4.00103000327
        serial_part = parts[-1]
        serial_number = serial_part.split('.')[-1] if '.' in serial_part else None
        
        # Parse start date and time: 20250717.1055
        date_time_match = re.match(r'(\d{8})\.(\d{4})', date_time_part)
        if not date_time_match:
            return None
        
        date_str = date_time_match.group(1)  # 20250717
        time_str = date_time_match.group(2)  # 1055
        
        # Extract end time: 1100
        end_time_match = re.search(r'-(\d{4})--', date_time_part)
        end_time = end_time_match.group(1) if end_time_match else None
        
        # Convert to datetime
        start_datetime = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M")
        
        return {
            'start_datetime': start_datetime,
            'end_time': end_time,
            'serial_number': serial_number,
            'filename': filename
        }
    except Exception as e:
        print(f"Error parsing filename {filename}: {str(e)}")
        return None


def parse_xml_to_dataframe(xml_content: bytes, filename_info: dict) -> pd.DataFrame:
    """
    Parse XML content and convert to DataFrame with only COUNTER_AGGREGATION counters
    """
    try:
        root = ET.fromstring(xml_content)
        
        # Get only counters that are in COUNTER_AGGREGATION
        valid_counters = set(COUNTER_AGGREGATION.keys())
        
        # Dictionary to store counter values
        counter_data = {}
        
        # Add metadata from filename
        counter_data['_time'] = filename_info.get('start_datetime')
        counter_data['serial_number'] = filename_info.get('serial_number')
        counter_data['filename'] = filename_info.get('filename')
        
        # Parse XML and extract counters
        # Look for measurement elements (adjust based on actual XML structure)
        for measInfo in root.findall('.//{*}measInfo'):
            for measValue in measInfo.findall('.//{*}measValue'):
                measObjLdn = measValue.get('measObjLdn', '')
                
                # Get all result values
                for result in measValue.findall('.//{*}r'):
                    # Get counter name from corresponding measType
                    p_value = result.get('p')
                    if p_value:
                        try:
                            index = int(p_value) - 1
                            measTypes = measInfo.findall('.//{*}measType')
                            if index < len(measTypes):
                                counter_name = measTypes[index].text
                                
                                # Only include if counter is in COUNTER_AGGREGATION
                                if counter_name in valid_counters:
                                    value = result.text
                                    try:
                                        counter_data[counter_name] = float(value) if value else 0
                                    except ValueError:
                                        counter_data[counter_name] = 0
                        except (ValueError, IndexError):
                            continue
        
        # Create DataFrame with single row
        df = pd.DataFrame([counter_data])
        return df
        
    except Exception as e:
        print(f"Error parsing XML: {str(e)}")
        return pd.DataFrame()


def connect_to_ftp(host: str, username: str, password: str, port: int = 21) -> FTP:
    """Connect to FTP server"""
    try:
        ftp = FTP()
        ftp.connect(host, port)
        ftp.login(username, password)
        return ftp
    except Exception as e:
        raise Exception(f"Failed to connect to FTP server: {str(e)}")


def download_and_extract_zip(ftp: FTP, zip_path: str) -> io.BytesIO:
    """Download ZIP file from FTP server"""
    try:
        # Get current working directory for debugging
        current_dir = ftp.pwd()
        print(f"FTP Current Directory: {current_dir}")
        
        # Try to list files to verify the path exists
        try:
            # Check if file exists
            file_list = ftp.nlst()
            print(f"Available files in current directory: {file_list}")
        except:
            pass
        
        zip_data = io.BytesIO()
        ftp.retrbinary(f'RETR {zip_path}', zip_data.write)
        zip_data.seek(0)
        return zip_data
    except Exception as e:
        current_dir = ftp.pwd() if ftp else "unknown"
        raise Exception(f"Failed to download ZIP file: {str(e)}. Current FTP directory: {current_dir}. Tried path: {zip_path}")

def process_xml_file_wrapper(xml_file_path: str) -> tuple:
    """Wrapper function for parallel processing of XML files"""
    try:
        file_info = parse_filename(Path(xml_file_path).name)
        with open(xml_file_path, 'rb') as f:
            xml_content = f.read()
            df = parse_xml_file(xml_content)
            
            if not df.empty and file_info and file_info.get('serial_number'):
                df['serial_number'] = file_info['serial_number']
            
            return (df, None) if not df.empty else (None, None)
    except Exception as e:
        return (None, f"{Path(xml_file_path).name}: {str(e)}")


def parse_xml_file(xml_content: bytes) -> pd.DataFrame:
    """
    Parse 3GPP XML performance counter file and convert to DataFrame.
    
    Args:
        xml_content: Raw XML content in bytes
        
    Returns:
        DataFrame with columns as counter names and one row per measValue
    """
    try:
        # Parse XML
        root = ET.fromstring(xml_content)
        
        # Define namespace
        ns = {'ns': 'http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec'}
        
        # Find all measInfo sections
        all_data = []
        
        for measInfo in root.findall('.//ns:measInfo', ns):
            # Extract time information
            granPeriod = measInfo.find('.//ns:granPeriod', ns)
            if granPeriod is not None:
                end_time = granPeriod.get('endTime')
            else:
                end_time = None
            
            # Extract measType elements (column names)
            measTypes = {}
            for measType in measInfo.findall('.//ns:measType', ns):
                position = measType.get('p')
                name = measType.text
                if position and name:
                    measTypes[position] = name
            
            # Extract measValue elements (data rows)
            for measValue in measInfo.findall('.//ns:measValue', ns):
                row_data = {'_time': end_time}
                
                # Extract measObjLdn if available
                measObjLdn = measValue.find('.//ns:measObjLdn', ns)
                if measObjLdn is not None and measObjLdn.text:
                    row_data['measObjLdn'] = measObjLdn.text
                
                # Extract all r elements (counter values)
                for r in measValue.findall('.//ns:r', ns):
                    position = r.get('p')
                    value = r.text
                    
                    if position in measTypes:
                        counter_name = measTypes[position]
                        # Convert value to numeric if possible
                        if value and value != 'NIL':
                            try:
                                row_data[counter_name] = float(value) if '.' in value else int(value)
                            except ValueError:
                                row_data[counter_name] = value
                        else:
                            row_data[counter_name] = 0
                
                all_data.append(row_data)
        
        # Create DataFrame
        if all_data:
            df = pd.DataFrame(all_data)
            
            # Convert _time to datetime
            if '_time' in df.columns:
                df['_time'] = pd.to_datetime(df['_time'], errors='coerce')
            
            return df
        else:
            return pd.DataFrame()
            
    except Exception as e:
        raise ValueError(f"Error parsing XML file: {str(e)}")

@router.post("/generateKpiReportFromFtpXml")
async def generate_kpi_report_from_ftp_xml(
    request: Request,
    ftp_host: Optional[str] = Form(None),
    ftp_username: Optional[str] = Form(None),
    ftp_password: Optional[str] = Form(None),
    ftp_port: int = Form(21),
    ftp_directory: Optional[str] = Form(None),
    folder_path: Optional[str] = Form(None),
    interval: Optional[str] = Form(None),
    startDate: Optional[datetime] = Form(None),
    endDate: Optional[datetime] = Form(None),
    serial_number: Optional[str] = Form(None),
    kpi_list: Optional[list[str]] = Form(None),
    return_type: Optional[str] = Form(None),
):
    ftp = None
    try:
        # Validate interval if provided
        if interval and interval not in ["1 hour", "1 day", "7 days"]:
            return {"status": "error", "message": "Invalid interval. Must be '1 hour', '1 day', '7 days', or omit for no aggregation"}
        
        # Validate that either FTP credentials or folder_path is provided
        use_ftp = bool(ftp_host and ftp_username and ftp_password)
        use_local = bool(folder_path)
        
        if not use_ftp and not use_local:
            return {"status": "error", "message": "Please provide either FTP credentials (ftp_host, ftp_username, ftp_password) or folder_path"}
        
        if use_ftp and use_local:
            return {"status": "error", "message": "Please provide either FTP credentials OR folder_path, not both"}
        
        all_dataframes = []
        failed_files = []
        
        if use_ftp:
            # Connect to FTP server
            ftp = connect_to_ftp(ftp_host or '', ftp_username or '', ftp_password or '', ftp_port)
            
            # Navigate to directory (skip if root directory)
            if ftp_directory and ftp_directory.strip() and ftp_directory.strip() != "/":
                ftp.cwd(ftp_directory)
            
            # List all XML files in the directory
            all_files = ftp.nlst()
            xml_files = [f for f in all_files if f.lower().endswith('.xml')]
            
            # Filter XML files before downloading by parsing filenames
            files_to_download = []
            for xml_filename in xml_files:
                # Parse filename to get metadata
                file_info = parse_filename(xml_filename)
                
                if not file_info:
                    continue
                
                # Apply filters
                # Filter by date range
                if startDate and file_info['start_datetime'] < startDate.replace(tzinfo=None):
                    continue
                if endDate and file_info['start_datetime'] > endDate.replace(tzinfo=None):
                    continue
                
                # Filter by serial number
                if serial_number and file_info['serial_number'] != serial_number:
                    continue
                
                # This file matches filters, add to download list
                files_to_download.append((xml_filename, file_info))
            
            if not files_to_download:
                ftp.quit()
                return {
                    "status": "error",
                    "message": f"No XML files matched the filter criteria. Found {len(xml_files)} XML files total."
                }
            
            # Download and process only filtered files
            for xml_filename, file_info in files_to_download:
                try:
                    # Download XML file directly
                    xml_data = io.BytesIO()
                    ftp.retrbinary(f'RETR {xml_filename}', xml_data.write)
                    xml_data.seek(0)
                    xml_content = xml_data.read()
                    
                    # Verify we got data
                    if len(xml_content) == 0:
                        print(f"Warning: {xml_filename} is empty")
                        failed_files.append(f"{xml_filename} (empty file)")
                        continue
                    
                    # Parse XML file
                    df = parse_xml_file(xml_content)
                    
                    # Add serial_number to dataframe if available from filename
                    if not df.empty and file_info and file_info.get('serial_number'):
                        df['serial_number'] = file_info['serial_number']
                    
                    if not df.empty:
                        all_dataframes.append(df)
                    else:
                        print(f"Warning: {xml_filename} parsed but contained no valid data")
                        
                except Exception as e:
                    # Log error but continue with other files
                    error_msg = str(e)
                    if "550" in error_msg:
                        print(f"Skipping {xml_filename}: File not found or not accessible (550 error)")
                        failed_files.append(f"{xml_filename} (550 - not accessible)")
                    else:
                        print(f"Error processing {xml_filename}: {error_msg}")
                        failed_files.append(f"{xml_filename} ({error_msg})")
                    continue
            
            # Close FTP connection
            ftp.quit()
            ftp = None
        
        else:
            # Use local folder path
            dir_path = Path(folder_path or '')
            if not dir_path.exists() or not dir_path.is_dir():
                return {"status": "error", "message": f"Directory not found: {folder_path}"}
            
            # Find all XML files in the directory
            xml_files = list(dir_path.glob("*.xml"))
            
            if not xml_files:
                return {"status": "error", "message": f"No XML files found in directory: {folder_path}"}
            
            # Filter XML files by parsing filenames
            files_to_process = []
            for xml_file in xml_files:
                # Parse filename to get metadata
                file_info = parse_filename(xml_file.name)
                
                if not file_info:
                    # If filename doesn't match expected pattern, skip filtering and include it
                    files_to_process.append((xml_file, None))
                    continue
                
                # Apply filters
                # Filter by date range
                if startDate and file_info['start_datetime'] < startDate.replace(tzinfo=None):
                    continue
                if endDate and file_info['start_datetime'] > endDate.replace(tzinfo=None):
                    continue
                
                # Filter by serial number
                if serial_number and file_info['serial_number'] != serial_number:
                    continue
                
                # This file matches filters, add to process list
                files_to_process.append((xml_file, file_info))
            
            if not files_to_process:
                return {
                    "status": "error",
                    "message": f"No XML files matched the filter criteria. Found {len(xml_files)} XML files total."
                }
            
            # Read and parse filtered XML files
            for xml_file, file_info in files_to_process:
                try:
                    with open(xml_file, 'rb') as f:
                        xml_content = f.read()
                        df = parse_xml_file(xml_content)
                        
                        # Add serial_number to dataframe if available from filename
                        if not df.empty and file_info and file_info.get('serial_number'):
                            df['serial_number'] = file_info['serial_number']
                        
                        if not df.empty:
                            all_dataframes.append(df)
                except Exception as e:
                    failed_files.append(f"{xml_file.name}: {str(e)}")
                    continue
        
        # Combine all DataFrames
        if not all_dataframes:
            error_msg = "No valid data found from XML files"
            if failed_files:
                error_msg += f". Failed files: {', '.join(failed_files)}"
            return {
                "status": "error",
                "message": error_msg
            }
        
        df = pd.concat(all_dataframes, ignore_index=True)
        
        # Sort by time
        if '_time' in df.columns:
            df = df.sort_values('_time').reset_index(drop=True)
        
        # If kpi_list is provided, calculate only those KPIs, otherwise calculate all
        kpis_to_calculate = kpi_list if kpi_list else list(KPI_FORMULAS.keys())
        
        # Apply aggregation if interval is provided
        if interval:
            # Aggregate data by interval with KPI-specific aggregation rules
            df = aggregate_dataframe_by_interval(df, interval, kpis_to_calculate)
        
        # Store original column order
        original_columns = df.columns.tolist()
        
        # Calculate each KPI and add as a new column
        for kpi_name in kpis_to_calculate:
            if kpi_name in KPI_FORMULAS:
                formula = KPI_FORMULAS[kpi_name]
                df[kpi_name] = calculate_kpi(df, formula)
        
        # Reorder columns: original columns first, then KPI columns in order
        kpi_columns = [kpi for kpi in kpis_to_calculate if kpi in df.columns]
        df = df[original_columns + kpi_columns]
        
        # Convert all datetime columns to string to preserve time
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col].apply(lambda x: x.strftime('%Y-%m-%d %H:%M:%S') if pd.notna(x) else None)
        
        # Convert DataFrame to list of dictionaries
        data_list = df.to_dict(orient='records')
        
        # Check return type
        if return_type and return_type.lower() == "chart":
            # Generate and return chart data only
            labels = df['_time'].tolist() if '_time' in df.columns else []
            
            # Create datasets for each KPI
            datasets = []
            for kpi_name in kpis_to_calculate:
                if kpi_name in df.columns:
                    datasets.append({
                        "label": kpi_name,
                        "data": df[kpi_name].tolist()
                    })
            
            response = {
                "status": "success",
                "chart": {
                    "labels": labels,
                    "datasets": datasets
                },
                "kpis_calculated": kpis_to_calculate
            }
            if interval:
                response["interval"] = interval
            return response
        
        # Check if file download is requested
        elif return_type and return_type.lower() in ["csv", "excel", "excel_chart"]:
            output = io.BytesIO()
            
            if return_type.lower() in ["excel", "excel_chart"]:
                # Create Excel file with openpyxl
                from openpyxl import Workbook
                from openpyxl.chart import LineChart, Reference
                
                wb = Workbook()
                ws = wb.active
                if ws is not None:
                    ws.title = "KPI Data"
                    
                    # Write headers with color formatting
                    from openpyxl.styles import PatternFill, Font
                    headers = df.columns.tolist()
                    for col_idx, header in enumerate(headers, start=1):
                        cell = ws.cell(row=1, column=col_idx, value=header)
                        # Apply color to KPI column headers
                        if header in KPI_COLORS:
                            cell.fill = PatternFill(start_color=KPI_COLORS[header], end_color=KPI_COLORS[header], fill_type="solid")
                            cell.font = Font(bold=True, color="FFFFFF")  # White text for better contrast
                        else:
                            cell.font = Font(bold=True)  # Just bold for non-KPI columns
                    
                    # Write data
                    for row_idx, row_data in enumerate(df.values, start=2):
                        for col_idx, value in enumerate(row_data, start=1):
                            ws.cell(row=row_idx, column=col_idx, value=value)
                    
                    # Add chart if excel_chart is requested
                    if return_type.lower() == "excel_chart":
                        from openpyxl.chart import BarChart
                        
                        # Find _time column
                        time_col_idx = headers.index('_time') + 1 if '_time' in headers else None
                        max_row = len(df) + 1
                        
                        if time_col_idx:
                            # CREATE SEPARATE SHEET FOR COMBINED CHARTS
                            combined_ws = wb.create_sheet(title="Combined Charts")
                            
                            # 1. COMBINED LINE CHART (All KPIs)
                            line_chart = LineChart()
                            line_chart.title = f"KPI Line Chart{' (' + interval + ')' if interval else ''}"
                            line_chart.style = 13
                            line_chart.y_axis.title = 'Values'
                            line_chart.x_axis.title = 'Time Period'
                            line_chart.height = 15
                            line_chart.width = 25
                            
                            # Add series for each KPI with unique color
                            for kpi_name in kpis_to_calculate:
                                if kpi_name in headers:
                                    kpi_col_idx = headers.index(kpi_name) + 1
                                    values = Reference(ws, min_col=kpi_col_idx, min_row=1, max_row=max_row)
                                    line_chart.add_data(values, titles_from_data=True)
                                    
                                    # Apply unique color to each KPI
                                    if line_chart.series and kpi_name in KPI_COLORS:
                                        series = line_chart.series[-1]
                                        series.graphicalProperties.line.solidFill = KPI_COLORS[kpi_name]
                                        series.graphicalProperties.line.width = 25000  # Line width
                                        series.smooth = False
                            
                            # Set category axis (time labels)
                            cats = Reference(ws, min_col=time_col_idx, min_row=2, max_row=max_row)
                            line_chart.set_categories(cats)
                            
                            # Add line chart to combined charts sheet
                            combined_ws.add_chart(line_chart, "A2")  # type: ignore
                            
                            # 2. COMBINED BAR CHART (All KPIs)
                            bar_chart = BarChart() 
                            bar_chart.type = "col"  # Column chart (vertical bars)
                            bar_chart.title = f"KPI Bar Chart{' (' + interval + ')' if interval else ''}"
                            bar_chart.style = 10
                            bar_chart.y_axis.title = 'Values'
                            bar_chart.x_axis.title = 'Time Period'
                            bar_chart.height = 15
                            bar_chart.width = 25
                            bar_chart.gapWidth = 30  # Reduce gap between bars for wider appearance
                            bar_chart.overlap = 0  # No overlap between series bars
                            
                            # Add series for each KPI with unique color
                            for kpi_name in kpis_to_calculate:
                                if kpi_name in headers:
                                    kpi_col_idx = headers.index(kpi_name) + 1
                                    values = Reference(ws, min_col=kpi_col_idx, min_row=1, max_row=max_row)
                                    bar_chart.add_data(values, titles_from_data=True)
                                    
                                    # Apply unique color to each KPI
                                    if bar_chart.series and kpi_name in KPI_COLORS:
                                        series = bar_chart.series[-1]
                                        series.graphicalProperties.solidFill = KPI_COLORS[kpi_name]
                            
                            # Set category axis
                            bar_chart.set_categories(cats)
                            
                            # Add bar chart to combined charts sheet (below line chart)
                            combined_ws.add_chart(bar_chart, "A32")  # type: ignore
                            
                            # 3. CREATE INDIVIDUAL SHEETS FOR EACH KPI
                            for kpi_name in kpis_to_calculate:
                                if kpi_name in headers:
                                    # Create new sheet for this KPI (sanitize sheet name)
                                    sheet_name = kpi_name[:31].replace('[', '').replace(']', '').replace('%', 'pct')
                                    kpi_ws = wb.create_sheet(title=sheet_name)
                                    
                                    # Write data at the top of the sheet
                                    # Write headers (time and this KPI only) at row 1
                                    header_cell_1 = kpi_ws.cell(row=1, column=1, value='_time')
                                    header_cell_2 = kpi_ws.cell(row=1, column=2, value=kpi_name)
                                    
                                    # Apply color to KPI header
                                    header_cell_1.font = Font(bold=True)
                                    if kpi_name in KPI_COLORS:
                                        header_cell_2.fill = PatternFill(start_color=KPI_COLORS[kpi_name], end_color=KPI_COLORS[kpi_name], fill_type="solid")
                                        header_cell_2.font = Font(bold=True, color="FFFFFF")
                                    else:
                                        header_cell_2.font = Font(bold=True)
                                    
                                    # Write data starting from row 2
                                    time_col_idx_orig = headers.index('_time')
                                    kpi_col_idx_orig = headers.index(kpi_name)
                                    
                                    for row_idx, row_data in enumerate(df.values, start=2):
                                        kpi_ws.cell(row=row_idx, column=1, value=row_data[time_col_idx_orig])
                                        kpi_ws.cell(row=row_idx, column=2, value=row_data[kpi_col_idx_orig])
                                    
                                    kpi_max_row = len(df) + 1
                                    
                                    # Create LINE CHART for this KPI - positioned to the right of data
                                    kpi_line_chart = LineChart()
                                    kpi_line_chart.title = f"{kpi_name} - Line Chart{' (' + interval + ')' if interval else ''}"
                                    kpi_line_chart.style = 13
                                    kpi_line_chart.y_axis.title = 'Values'
                                    kpi_line_chart.x_axis.title = 'Time Period'
                                    kpi_line_chart.height = 15
                                    kpi_line_chart.width = 25
                                    
                                    # Add data
                                    kpi_values = Reference(kpi_ws, min_col=2, min_row=1, max_row=kpi_max_row)
                                    kpi_line_chart.add_data(kpi_values, titles_from_data=True)
                                    
                                    # Apply color
                                    if kpi_line_chart.series and kpi_name in KPI_COLORS:
                                        series = kpi_line_chart.series[-1]
                                        series.graphicalProperties.line.solidFill = KPI_COLORS[kpi_name]
                                        series.graphicalProperties.line.width = 25000
                                        series.smooth = False
                                    
                                    # Set category axis
                                    kpi_cats = Reference(kpi_ws, min_col=1, min_row=2, max_row=kpi_max_row)
                                    kpi_line_chart.set_categories(kpi_cats)
                                    
                                    # Add to sheet - positioned to the right of the data columns
                                    kpi_ws.add_chart(kpi_line_chart, "D2")
                                    
                                    # Create BAR CHART for this KPI
                                    kpi_bar_chart = BarChart()
                                    kpi_bar_chart.type = "col"
                                    kpi_bar_chart.title = f"{kpi_name} - Bar Chart{' (' + interval + ')' if interval else ''}"
                                    kpi_bar_chart.style = 10
                                    kpi_bar_chart.y_axis.title = 'Values'
                                    kpi_bar_chart.x_axis.title = 'Time Period'
                                    kpi_bar_chart.height = 15
                                    kpi_bar_chart.width = 25
                                    kpi_bar_chart.gapWidth = 50  # Reduce gap between bars for wider appearance
                                    kpi_bar_chart.overlap = 0  # No overlap
                                    
                                    # Add data
                                    kpi_bar_chart.add_data(kpi_values, titles_from_data=True)
                                    
                                    # Apply color
                                    if kpi_bar_chart.series and kpi_name in KPI_COLORS:
                                        series = kpi_bar_chart.series[-1]
                                        series.graphicalProperties.solidFill = KPI_COLORS[kpi_name]
                                    
                                    # Set category axis
                                    kpi_bar_chart.set_categories(kpi_cats)
                                    
                                    # Add to sheet (below line chart)
                                    kpi_ws.add_chart(kpi_bar_chart, "D32")
                
                wb.save(output)
                media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                filename = "kpi_report_ftp.xlsx"
            else:
                df.to_csv(output, index=False)
                media_type = "text/csv"
                filename = "kpi_report_ftp.csv"
            
            output.seek(0)
            
            # Return file as download
            return StreamingResponse(
                output,
                media_type=media_type,
                headers={"Content-Disposition": f"attachment; filename={filename}"}
            )
        else:
            # Return JSON with list
            response = {
                "status": "success",
                "data": data_list,
                "total_rows": len(data_list),
                "files_processed": len(all_dataframes),
                "kpis_calculated": kpis_to_calculate
            }
            if failed_files:
                response["failed_files"] = failed_files
            if interval:
                response["interval"] = interval
            return response
        
    except Exception as e:
        if ftp:
            try:
                ftp.quit()
            except:
                pass
        return {"status": "error", "message": str(e)}

