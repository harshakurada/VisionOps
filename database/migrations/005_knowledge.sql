-- VisionOps AI database, version 5: manuals, semantic search and the assistant.
-- Run once in Supabase, after 004: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

alter table public.documents add column sha256 text;
alter table public.documents add column passages integer;
alter table public.documents add column error text;
-- The same file cannot be added twice, unless the first try failed
create unique index documents_one_copy on public.documents (sha256) where status <> 'failed';

-- What an answer was based on, kept with the answer even if the manual is deleted later
alter table public.messages add column details jsonb not null default '{}';

create function public.start_document(
  p_actor uuid, p_title text, p_license text, p_sha256 text, p_pages integer, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare new_id text;
begin
  insert into public.documents (title, license, sha256, pages, uploaded_by)
  values (p_title, p_license, p_sha256, p_pages, p_actor)
  on conflict (sha256) where status <> 'failed' do nothing
  returning id into new_id;
  if new_id is null then
    raise exception using errcode = 'PT409', message = 'This exact file was already added.';
  end if;
  perform public.write_audit(p_actor, 'Document added', new_id, p_request_id);
  return new_id;
end $$;

-- p_chunks: [{page, chunk_index, content, embedding}], where the embedding is text such as [0.1,0.2]
create function public.save_chunks(p_id text, p_chunks jsonb) returns void
language sql set search_path = '' as $$
  insert into public.document_chunks (document_id, page, chunk_index, content, embedding)
  select p_id, c.page, c.chunk_index, c.content, c.embedding::extensions.vector(384)
  from jsonb_to_recordset(p_chunks) as c(page integer, chunk_index integer, content text, embedding text)
$$;

create function public.finish_document(p_id text) returns void
language sql set search_path = '' as $$
  update public.documents set status = 'ready',
    passages = (select count(*) from public.document_chunks where document_id = p_id)
  where id = p_id and status = 'processing'
$$;

-- Marks one document as failed. Without an ID: every unfinished one, because a restart stops them all.
create function public.fail_documents(p_error text, p_id text default null) returns integer
language plpgsql set search_path = '' as $$
declare total integer;
begin
  delete from public.document_chunks c using public.documents d
  where c.document_id = d.id and d.status = 'processing' and (p_id is null or d.id = p_id);
  update public.documents set status = 'failed', error = p_error
  where status = 'processing' and (p_id is null or id = p_id);
  get diagnostics total = row_count;
  return total;
end $$;

create function public.delete_document(p_actor uuid, p_id text, p_request_id text) returns void
language plpgsql set search_path = '' as $$
begin
  delete from public.documents where id = p_id;
  if not found then
    raise exception using errcode = 'PT404', message = 'That document does not exist.';
  end if;
  perform public.write_audit(p_actor, 'Document deleted', p_id, p_request_id);
end $$;

-- The passages closest in meaning. Every passage is compared, so the result is exact.
-- An index would only approximate it, and is not needed for a few thousand passages.
create function public.match_chunks(p_embedding text, p_limit integer, p_document_id text default null)
returns table (id bigint, document_id text, title text, page integer, content text, similarity double precision)
language sql stable set search_path = '' as $$
  select c.id, c.document_id, d.title, c.page, c.content,
         1 - (c.embedding operator(extensions.<=>) p_embedding::extensions.vector(384))
  from public.document_chunks c join public.documents d on d.id = c.document_id
  where d.status = 'ready' and (p_document_id is null or d.id = p_document_id)
  order by c.embedding operator(extensions.<=>) p_embedding::extensions.vector(384), c.id
  limit p_limit
$$;

-- Saves a question and its answer together, and starts a conversation if there is none yet.
create function public.save_exchange(
  p_actor uuid, p_conversation_id uuid, p_question text, p_answer text, p_chunk_ids bigint[],
  p_model text, p_tokens integer, p_details jsonb
) returns uuid
language plpgsql set search_path = '' as $$
declare found_id uuid := p_conversation_id;
begin
  if found_id is null then
    insert into public.conversations (user_id, title) values (p_actor, left(p_question, 80)) returning id into found_id;
  elsif not exists (select 1 from public.conversations where id = found_id and user_id = p_actor) then
    raise exception using errcode = 'PT404', message = 'That conversation does not exist.';
  end if;
  insert into public.messages (conversation_id, role, content) values (found_id, 'user', p_question);
  insert into public.messages (conversation_id, role, content, cited_chunk_ids, model, tokens_used, details)
  values (found_id, 'assistant', p_answer, p_chunk_ids, p_model, p_tokens, p_details);
  return found_id;
end $$;

revoke execute on function public.start_document, public.save_chunks, public.finish_document, public.fail_documents,
  public.delete_document, public.match_chunks, public.save_exchange from public, anon, authenticated;
grant execute on function public.start_document, public.save_chunks, public.finish_document, public.fail_documents,
  public.delete_document, public.match_chunks, public.save_exchange to service_role;

commit;

notify pgrst, 'reload schema';
