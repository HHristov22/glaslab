All routes under /api. JSON except multipart & audio. Error detail Bulgarian string.
GET /state returns
{ready:boolean (baseline demo), voices:[{id,name,language,description,origin,active:string|null}],prompts:[{id,split,display_text,spoken_text}],recordings:[{id,voice_id,prompt_id,spoken_text,normalized,duration:number seconds,issues:string[] Bulgarian,accepted:boolean}],datasets:[{id,voice_id,count:number}],jobs:[{id,voice_id,dataset_id,device,epochs,batch_size,base,status:queued|running|stopping|stopped|failed|completed,progress:{step?,epoch?,loss?,seconds?,checkpoint?,error?}}],versions:[{voice_id,revision,approved:boolean}]}
POST /voices {id,name,language:'bg',description,origin} (origin free text confirming consent), preseed hristo_bg. PATCH /voices/{id} same except id. DELETE /voices/{id}.
POST /recordings multipart voice_id,prompt_id,spoken_text,file -> recording auto accepted if issues empty. POST /recordings/{id}/accept for manual override. DELETE /recordings/{id}. GET /recordings/{id}/audio. Batch import loop in client.
POST /datasets {voice_id} -> dataset. POST /jobs {voice_id,dataset_id,base:'dimitar'|'scratch',device:'cpu'|'cuda'|'mps',epochs,batch_size} -> job. Output private/runs/{id}. POST /jobs/{id}/stop or /resume.
GET /demo WAV. POST /compare {revision:'dimitar' or version revision,prompt_id:evaluation prompt ID} -> WAV headers X-Latency-Ms X-RTF. POST /ratings {revision,prompt_id,naturalness,similarity,stress,clarity} 1-5. POST /preview {revision,text} -> WAV.
POST /versions/{revision}/approve or /activate (also rollback). GET /versions/{revision}/download zip. POST /voices/{id}/deactivate.

Voice payloads accept an optional avatar string up to 12 characters. PATCH /recordings/{id} {spoken_text} resets acceptance until review. POST /prompts {voice_id,display_text,spoken_text} adds a private training prompt, returned in state with voice_id. Filter custom prompts by voice_id. Shared evaluation prompts cannot be added as training texts.

GET /datasets/{id}/download returns the verified private corpus ZIP. POST /jobs optionally accepts output_name (up to 32 lowercase ASCII letters, digits and underscores). The server appends an immutable random run ID inside private/runs. progress also reports loss_d, mel, checkpoint_step, max_rss_bytes and device-specific memory counters.
