-- Run only in the chosen Supabase development project, as its storage administrator.
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types)
values ('evidence','evidence',false,8000000,array['image/png','image/jpeg','audio/webm','audio/ogg'])
on conflict(id) do update set public=false;
select id,public,file_size_limit,allowed_mime_types from storage.buckets where id='evidence';
