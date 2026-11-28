-- data_status: outcome of each patient's Surescripts pulls (drives DATA-CONF-001).
-- A pull counts as successful when a response was received with no Surescripts error.
-- TODO(eng): confirm with the Surescripts integration owners that this matches "success" in the
--            monthly errors export.
-- Bind parameters: :no_affiliate_filter, :affiliate_ids, :excluded_org_ids
WITH pop AS (
    SELECT patient_id
    FROM (
        SELECT c.patient_id, c.organization_id, c.organization_affiliate_id,
               ROW_NUMBER() OVER (PARTITION BY c.patient_id ORDER BY c.id DESC) AS rn
        FROM consultations c
        WHERE c.deleted_at IS NULL
    ) l
    WHERE l.rn = 1
      AND (:no_affiliate_filter = 1 OR l.organization_affiliate_id IN :affiliate_ids)
      AND l.organization_id NOT IN :excluded_org_ids
),
pulls AS (
    SELECT f.patient_id,
           f.created_at,
           f.response_received_on,
           CASE WHEN f.response_received = 1
                 AND (f.surescripts_error IS NULL OR f.surescripts_error = '')
                THEN 1 ELSE 0 END AS ok,
           ROW_NUMBER() OVER (PARTITION BY f.patient_id ORDER BY f.created_at DESC, f.id DESC) AS rn
    FROM sure_scripts_patient_file_patients f
    JOIN pop p ON p.patient_id = f.patient_id
)
SELECT
    patient_id,
    MAX(CASE WHEN rn = 1 THEN (CASE WHEN ok = 1 THEN 'success' ELSE 'failed' END) END) AS last_status,
    MAX(CASE WHEN ok = 1 THEN COALESCE(response_received_on, created_at) END)          AS last_success_date
FROM pulls
GROUP BY patient_id
