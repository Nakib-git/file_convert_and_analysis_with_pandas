from datetime import datetime
from typing import Optional
import pandas as pd
import io
from fastapi import APIRouter, Form, Request, UploadFile, File
from fastapi.responses import StreamingResponse


router = APIRouter(prefix="/counter", tags=["counterRouter"])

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
    kpi_list: Optional[list[str]] = Form(None),
    return_type: Optional[str] = Form(None),
    file: UploadFile = File(...)
):
    try:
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
        
        # Preserve original row order
        df = df.reset_index(drop=True)
        
        # Filter by date if startDate and endDate are provided
        if '_time' in df.columns and (startDate or endDate):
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
        
        # Store original column order, but exclude KPI columns that will be calculated
        original_columns = [col for col in df.columns.tolist() if col not in KPI_FORMULAS]
        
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
        
        # Check if file download is requested
        if return_type and return_type.lower() in ["csv", "excel"]:
            # Prepare output
            output = io.BytesIO()
            
            # Determine output format
            if return_type.lower() == "excel":
                df.to_excel(output, index=False, engine='openpyxl')
                media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                filename = "kpi_report.xlsx"
            else:
                df.to_csv(output, index=False)
                media_type = "text/csv"
                filename = "kpi_report.csv"
            
            output.seek(0)
            
            # Return file as download
            return StreamingResponse(
                output,
                media_type=media_type,
                headers={"Content-Disposition": f"attachment; filename={filename}"}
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


@router.post("/generateAggregatedKpiReport")
async def generate_aggregated_kpi_report(
    request: Request,
    interval: str = Form(...),
    startDate: Optional[datetime] = Form(None),
    endDate: Optional[datetime] = Form(None),
    division: Optional[str] = Form(None),
    district: Optional[str] = Form(None),
    town: Optional[str] = Form(None),
    site: Optional[str] = Form(None),
    radio_serial_number: Optional[str] = Form(None),
    kpi_list: Optional[list[str]] = Form(None),
    return_type: Optional[str] = Form(None),
    file: UploadFile = File(...)
):
    try:
        # Validate interval
        if interval not in ["1 hour", "1 day", "7 days"]:
            return {"status": "error", "message": "Invalid interval. Must be '1 hour', '1 day', or '7 days'"}
        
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
        
        # Filter by date if startDate and endDate are provided
        if '_time' in df.columns and (startDate or endDate):
            df['_time'] = pd.to_datetime(df['_time'], errors='coerce')
            
            if startDate:
                df = df[df['_time'] >= pd.Timestamp(startDate)]
            if endDate:
                df = df[df['_time'] <= pd.Timestamp(endDate)]
        
        # Filter by hierarchy parameters if provided
        if division and 'Division' in df.columns:
            df = df[df['Division'].str.contains(division, case=False, na=False)]
        
        if district and 'District' in df.columns:
            df = df[df['District'].str.contains(district, case=False, na=False)]
        
        if town and 'Town' in df.columns:
            df = df[df['Town'].str.contains(town, case=False, na=False)]
        
        if radio_serial_number and 'serial' in df.columns:
            df = df[df['serial'].str.contains(radio_serial_number, case=False, na=False)]

        if site and 'siteId' in df.columns:
            df = df[df['siteId'].str.contains(site, case=False, na=False)]    
        
        # If kpi_list is provided, calculate only those KPIs, otherwise calculate all
        kpis_to_calculate = kpi_list if kpi_list else list(KPI_FORMULAS.keys())
        
        # Aggregate data by interval with KPI-specific aggregation rules
        df_agg = aggregate_dataframe_by_interval(df, interval, kpis_to_calculate)
        
        # Store original column order, but exclude KPI columns that will be calculated
        original_columns = [col for col in df_agg.columns.tolist() if col not in KPI_FORMULAS]
        
        # Calculate each KPI and add as a new column
        for kpi_name in kpis_to_calculate:
            if kpi_name in KPI_FORMULAS:
                formula = KPI_FORMULAS[kpi_name]
                df_agg[kpi_name] = calculate_kpi_aggregated(df_agg, formula, kpi_name)
        
        # Reorder columns: original columns first, then KPI columns in order
        kpi_columns = [kpi for kpi in kpis_to_calculate if kpi in df_agg.columns]
        df_agg = df_agg[original_columns + kpi_columns]
        
        # Convert all datetime columns to string to preserve time
        for col in df_agg.columns:
            if pd.api.types.is_datetime64_any_dtype(df_agg[col]):
                df_agg[col] = df_agg[col].apply(lambda x: x.strftime('%Y-%m-%d %H:%M:%S') if pd.notna(x) else None)
        
        # Convert DataFrame to list of dictionaries
        data_list = df_agg.to_dict(orient='records')
        
        # Check return type
        if return_type and return_type.lower() == "chart":
            # Generate and return chart data only
            labels = df_agg['_time'].tolist()
            
            # Create datasets for each KPI
            datasets = []
            for kpi_name in kpis_to_calculate:
                if kpi_name in df_agg.columns:
                    datasets.append({
                        "label": kpi_name,
                        "data": df_agg[kpi_name].tolist()
                    })
            
            return {
                "status": "success",
                "chart": {
                    "labels": labels,
                    "datasets": datasets
                },
                "interval": interval,
                "kpis_calculated": kpis_to_calculate
            }
        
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
                    headers = df_agg.columns.tolist()
                    for col_idx, header in enumerate(headers, start=1):
                        cell = ws.cell(row=1, column=col_idx, value=header)
                        # Apply color to KPI column headers
                        if header in KPI_COLORS:
                            cell.fill = PatternFill(start_color=KPI_COLORS[header], end_color=KPI_COLORS[header], fill_type="solid")
                            cell.font = Font(bold=True, color="FFFFFF")  # White text for better contrast
                        else:
                            cell.font = Font(bold=True)  # Just bold for non-KPI columns
                    
                    # Write data
                    for row_idx, row_data in enumerate(df_agg.values, start=2):
                        for col_idx, value in enumerate(row_data, start=1):
                            ws.cell(row=row_idx, column=col_idx, value=value)
                    
                    # Add chart if excel_chart is requested
                    if return_type.lower() == "excel_chart":
                        from openpyxl.chart import BarChart, PieChart
                        
                        time_col_idx = headers.index('_time') + 1
                        max_row = len(df_agg) + 1
                        
                        # CREATE SEPARATE SHEET FOR COMBINED CHARTS
                        combined_ws = wb.create_sheet(title="Combined Charts")
                        
                        # 1. COMBINED LINE CHART (All KPIs)
                        line_chart = LineChart()
                        line_chart.title = f"KPI Line Chart ({interval})"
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
                        combined_ws.add_chart(line_chart, "A2") # type: ignore
                        
                        # 2. COMBINED BAR CHART (All KPIs)
                        bar_chart = BarChart()
                        bar_chart.type = "col"  # Column chart (vertical bars)
                        bar_chart.title = f"KPI Bar Chart ({interval})"
                        bar_chart.style = 10
                        bar_chart.y_axis.title = 'Values'
                        bar_chart.x_axis.title = 'Time Period'
                        bar_chart.height = 15
                        bar_chart.width = 25
                        bar_chart.gapWidth = 30  # Reduce gap between bars for wider appearance (default 150, smaller = wider bars)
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
                        combined_ws.add_chart(bar_chart, "A32") # type: ignore
                        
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
                                from openpyxl.styles import PatternFill, Font
                                header_cell_1.font = Font(bold=True)
                                if kpi_name in KPI_COLORS:
                                    header_cell_2.fill = PatternFill(start_color=KPI_COLORS[kpi_name], end_color=KPI_COLORS[kpi_name], fill_type="solid")
                                    header_cell_2.font = Font(bold=True, color="FFFFFF")
                                else:
                                    header_cell_2.font = Font(bold=True)
                                
                                # Write data starting from row 2
                                time_col_idx_orig = headers.index('_time')
                                kpi_col_idx_orig = headers.index(kpi_name)
                                
                                for row_idx, row_data in enumerate(df_agg.values, start=2):
                                    kpi_ws.cell(row=row_idx, column=1, value=row_data[time_col_idx_orig])
                                    kpi_ws.cell(row=row_idx, column=2, value=row_data[kpi_col_idx_orig])
                                
                                kpi_max_row = len(df_agg) + 1
                                
                                # Create LINE CHART for this KPI - positioned to the right of data
                                kpi_line_chart = LineChart()
                                kpi_line_chart.title = f"{kpi_name} - Line Chart ({interval})"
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
                                kpi_bar_chart.title = f"{kpi_name} - Bar Chart ({interval})"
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
                filename = "kpi_aggregated_report.xlsx"
            else:
                df_agg.to_csv(output, index=False)
                media_type = "text/csv"
                filename = "kpi_aggregated_report.csv"
            
            output.seek(0)
            
            return StreamingResponse(
                output,
                media_type=media_type,
                headers={"Content-Disposition": f"attachment; filename={filename}"}
            )
        else:
            # Return JSON with data list
            return {
                "status": "success",
                "data": data_list,
                "total_rows": len(data_list),
                "interval": interval,
                "kpis_calculated": kpis_to_calculate
            }
        
    except Exception as e:
        return {"status": "error", "message": str(e)}

