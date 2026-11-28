-- diagnoses: ICD-10 codes from FHIR conditions (same source as Domo 402de45f).
-- Domo applies no deleted_at or status filter; this query excludes soft-deleted conditions.
-- Set CRE_DX_INCLUDE_DELETED=1 for strict Domo parity (see docs/READ_REPLICA.md).
-- fhir_codeable_concepts holds ~1.5B rows: the join is driven from the population and uses the
-- (resourceable_type, resourceable_id) index.
-- Bind parameters: :include_deleted, :no_affiliate_filter, :affiliate_ids, :excluded_org_ids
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
)
SELECT DISTINCT
    fpc.patient_id     AS patient_id,
    fcc.code           AS code,
    fpc.asserter_date  AS asserted_date
FROM pop p
JOIN fhir_patient_condition fpc ON fpc.patient_id = p.patient_id
JOIN fhir_codeable_concepts fcc ON fcc.resourceable_type = 3
                               AND fcc.resourceable_id = fpc.id
                               AND fcc.type = 'code_icd10'
WHERE (:include_deleted = 1 OR fpc.deleted_at IS NULL)
