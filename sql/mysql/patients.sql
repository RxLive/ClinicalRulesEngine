-- patients: one row per patient, attributes from the consult with the highest ID
-- (same rule as Domo "Updated Azure Base Population For STARS Query", 099ac0b8).
-- Portable SQL: runs on MySQL 8 / MariaDB 10.4+ (read replica) and SQLite (tests).
-- Bind parameters:
--   :no_affiliate_filter  1 = all affiliates, 0 = only :affiliate_ids
--   :affiliate_ids        expanding list of organization_affiliate_id
--   :excluded_org_ids     expanding list of organization_id to drop (Domo hard-codes ~45; see docs/READ_REPLICA.md)
--
-- TODO(eng): confirm the gender column on patient_info and where the patient-level MRL rx_id lives.
--            Today rx_id is taken from organizations.rx_id, which may be the organization's ID, not the patient's.
WITH latest AS (
    SELECT c.*,
           ROW_NUMBER() OVER (PARTITION BY c.patient_id ORDER BY c.id DESC) AS rn
    FROM consultations c
    WHERE c.deleted_at IS NULL
)
SELECT
    l.patient_id                         AS patient_id,
    pi.dob                               AS dob,
    pi.gender                            AS gender,
    LOWER(COALESCE(pi.patient_status, '')) AS patient_status,
    o.name                               AS organization,
    a.name                               AS affiliate,
    oo.name                              AS office,
    o.rx_id                              AS rx_id,
    l.ehr_account_number                 AS ehr_account_number,
    l.organization_id                    AS organization_id,
    l.organization_affiliate_id          AS organization_affiliate_id,
    l.id                                 AS consultation_id,
    CASE
        WHEN l.current_status_id = 277 THEN 'deceased'
        WHEN l.current_status_id = 271 THEN 'do_not_call'
        WHEN l.current_status_id = 285 THEN 'opt_out'
        WHEN l.current_status_id = 291 THEN 'ltc'
        WHEN l.current_status_id IN (283, 292, 293) THEN 'no_longer_eligible'
        ELSE ''
    END                                  AS stop_status
FROM latest l
LEFT JOIN patient_info pi            ON pi.patient_id = l.patient_id
LEFT JOIN organizations o            ON o.id = l.organization_id
LEFT JOIN organization_affiliates a  ON a.id = l.organization_affiliate_id
LEFT JOIN organization_offices oo    ON oo.id = l.organization_office_id
WHERE l.rn = 1
  AND (:no_affiliate_filter = 1 OR l.organization_affiliate_id IN :affiliate_ids)
  AND l.organization_id NOT IN :excluded_org_ids
