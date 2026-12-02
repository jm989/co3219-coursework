-- Run only on an isolated local test database. Transaction always rolls back.
BEGIN;
INSERT INTO storytelling.stories(id,title) VALUES
 ('00000000-0000-0000-0000-000000000001','Schema test');
INSERT INTO storytelling.rounds(id,story_id,base_version,request) VALUES
 ('00000000-0000-0000-0000-000000000002',
  '00000000-0000-0000-0000-000000000001',0,'Next scene');
DO $$
BEGIN
  BEGIN
    INSERT INTO storytelling.rounds(id,story_id,base_version,request) VALUES
     ('00000000-0000-0000-0000-000000000003',
      '00000000-0000-0000-0000-000000000001',0,'Conflicting round');
    RAISE EXCEPTION 'Expected active-round uniqueness violation';
  EXCEPTION WHEN unique_violation THEN NULL;
  END;
  BEGIN
    INSERT INTO storytelling.tasks(id,round_id,type,base_version,context,instructions,status)
    VALUES ('00000000-0000-0000-0000-000000000004',
      '00000000-0000-0000-0000-000000000002','propose',0,'{}','Next','leased');
    RAISE EXCEPTION 'Expected lease fields constraint';
  EXCEPTION WHEN check_violation THEN NULL;
  END;
END $$;
INSERT INTO storytelling.story_versions(story_id,version,content,facts)
VALUES ('00000000-0000-0000-0000-000000000001',0,'','[]');
-- A conditional update accepts exactly one writer for the same base version.
DO $$
DECLARE n integer;
BEGIN
  UPDATE storytelling.stories SET content='accepted',version=version+1 WHERE
    id='00000000-0000-0000-0000-000000000001' AND version=0;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 1 THEN RAISE EXCEPTION 'First version update not accepted'; END IF;
  UPDATE storytelling.stories SET content='stale',version=version+1 WHERE
    id='00000000-0000-0000-0000-000000000001' AND version=0;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 0 THEN RAISE EXCEPTION 'Stale version update accepted'; END IF;
END $$;
ROLLBACK;
