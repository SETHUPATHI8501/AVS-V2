SET UNICODE=ON.

* =============================================.
* ASVRF ADFI v2.2 - SPSS DESCRIPTIVE VALIDATION.
* Both cohorts are synthetic; keep them separate.
* =============================================.

* ---------- D1 DEVELOPMENT DATASET ----------.

GET DATA
 /TYPE=TXT
 /FILE='C:\Users\wwwse\OneDrive\Documents\Downloads\ard\backend\ml\datasets\d1_adfi_dev.csv'
 /ENCODING='UTF8'
 /DELIMITERS=","
 /QUALIFIER='"'
 /ARRANGEMENT=DELIMITED
 /FIRSTCASE=2
 /VARIABLES=
 record_id A40
 device_group_id A40
 session_group_id A50
 capacity_gb F12.2
 interface A20
 device_type A40
 filesystem A20
 read_only F2.0
 manufacturer_vendor A40
 rota F3.0
 health_status A20
 power_on_hours F12.0
 wear_level_pct F8.2
 smart_supported F2.0
 removable_flag F2.0
 target_category A50
 source_type A20
 is_simulated A8
 split_role A20
 schema_version A30.
EXECUTE.

DATASET NAME D1.
FREQUENCIES VARIABLES=target_category manufacturer_vendor source_type is_simulated split_role.
DESCRIPTIVES VARIABLES=capacity_gb power_on_hours wear_level_pct
 /STATISTICS=MEAN STDDEV MIN MAX.
CROSSTABS
 /TABLES=target_category BY manufacturer_vendor
 /CELLS=COUNT ROW.
SAVE OUTFILE='C:\Users\wwwse\OneDrive\Documents\Downloads\ard\backend\ml\spss_validation\d1_adfi_dev.sav'
 /COMPRESSED.

* ---------- D5 INDEPENDENT DATASET ----------.

GET DATA
 /TYPE=TXT
 /FILE='C:\Users\wwwse\OneDrive\Documents\Downloads\ard\backend\ml\datasets\d5_adfi_independent.csv'
 /ENCODING='UTF8'
 /DELIMITERS=","
 /QUALIFIER='"'
 /ARRANGEMENT=DELIMITED
 /FIRSTCASE=2
 /VARIABLES=
 record_id A40
 device_group_id A40
 session_group_id A50
 capacity_gb F12.2
 interface A20
 device_type A40
 filesystem A20
 read_only F2.0
 manufacturer_vendor A40
 rota F3.0
 health_status A20
 power_on_hours F12.0
 wear_level_pct F8.2
 smart_supported F2.0
 removable_flag F2.0
 target_category A50
 source_type A20
 is_simulated A8
 split_role A20
 schema_version A30.
EXECUTE.

DATASET NAME D5.
FREQUENCIES VARIABLES=target_category manufacturer_vendor source_type is_simulated split_role.
DESCRIPTIVES VARIABLES=capacity_gb power_on_hours wear_level_pct
 /STATISTICS=MEAN STDDEV MIN MAX.
CROSSTABS
 /TABLES=target_category BY manufacturer_vendor
 /CELLS=COUNT ROW.
SAVE OUTFILE='C:\Users\wwwse\OneDrive\Documents\Downloads\ard\backend\ml\spss_validation\d5_adfi_independent.sav'
 /COMPRESSED.

OUTPUT SAVE OUTFILE='C:\Users\wwwse\OneDrive\Documents\Downloads\ard\backend\ml\spss_validation\adfi_descriptive_validation.spv'.
