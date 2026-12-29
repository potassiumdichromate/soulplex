import { useState } from "react";
import { api, type Experience } from "../api";
import { useStore } from "../store";

const topics = [
  ["natural","Was the conversation natural?"],
  ["values","Did it get your values right?"],
  ["boundaries","Did it respect your boundaries?"],
  ["decision","Did the replay help you decide whether to meet?"],
  ["trust","Would you trust your twin on another date?"],
] as const;
const voices = [
  ["","Use my original settings"],
  ["warm","Warmer and more attentive"],
  ["direct","Shorter and more direct"],
  ["playful","A little more playful"],
  ["slow","Take things slowly"],
  ["curious","Ask more follow-ups"],
];
const examples:Record<string,string> = {
  warm:"I’d love that. Is there a café where you feel at home?",
  direct:"Coffee sounds good. Saturday afternoon?",
  playful:"Coffee sounds good. How serious are you about finding the best croissant?",
  slow:"I’d like to talk a little more before we make plans.",
  curious:"You mentioned a favourite café. What keeps you going back?"
};
const ratings = [["yes","Yes"],["somewhat","Partly"],["no","No"]];

export function VoiceChoice() {
  const {user,perform,load,busy} = useStore();
  const current = user?.studio?.voice_adjustment || "";
  const [choice,setChoice] = useState(current);
  return <details className="voice-choice">
    <summary>Adjust my twin’s voice</summary>
    <p className="fine">Your next date will use this tone as guidance. Your private ratings and the line you picked stay out of the prompt. Reset here or in My twin.</p>
    <label>Conversation style
      <select value={choice} onChange={e=>setChoice(e.target.value)}>
        {voices.map(([id,name])=><option key={id} value={id}>{name}</option>)}
      </select>
    </label>
    {examples[choice] && <div className="tone-example" role="status">
      <small>Example reply to a coffee invitation · scripted</small>
      <p>“{examples[choice]}”</p>
    </div>}
    <button className="btn primary sm" disabled={busy || choice===current} onClick={()=>perform(async()=>{
      await api("/twin/voice","PUT",{voice:choice,previous:current});
      await load();
    })}>
      {choice===current?"Saved setting":choice?"Use on future dates":"Restore original settings"}
    </button>
  </details>;
}

export function TwinReview({s}:{s:Experience}) {
  const {user,perform,load,loadScenes,busy,go} = useStore();
  const fb = s.mine.feedback || {};
  const [rating,setRating] = useState(String(fb.represented || ""));
  const [line,setLine] = useState<number|null>(typeof fb.line==="number"?fb.line:null);
  const [answers,setAnswers] = useState<Record<string,string>>((fb.answers || {}) as Record<string,string>);
  const [better,setBetter] = useState("");
  const [editing,setEditing] = useState(!fb.review_version);
  const lines = (s.output.dialogue || []).map((m,i)=>({...m,i})).filter(m=>m.speaker_id===user?.id);
  if (!lines.length || s.chat==="closed") return null;
  const concern = ["no","somewhat"].includes(answers.boundaries);
  return <section className="fidelity-card">
    <span className="eyebrow">Only you · Optional</span>
    <h3>Did that sound like you?</h3>
    {editing ? <>
      <div className="fidelity-options" role="group" aria-label="Did your twin sound like you?">
        {ratings.map(([id,label])=><button key={id} aria-pressed={id===rating} onClick={()=>setRating(id)}>{label}</button>)}
      </div>
      {rating && <>
        <details className="fidelity-lines">
          <summary>{line===null?"Pick a line that shaped your answer":"One line selected · Change"}</summary>
          {lines.map(l=><button key={l.i} aria-pressed={l.i===line} onClick={()=>setLine(l.i===line?null:l.i)}>“{l.text}”</button>)}
        </details>
        {rating!=="yes" && <label className="fidelity-better">What would be more like you? <small>Optional</small>
          <textarea rows={2} maxLength={300} value={better} onChange={e=>setBetter(e.target.value)} placeholder="e.g. I joke more, and I'd never ask that so early"/>
        </label>}
        <div className="fidelity-length">
          <p id={"len-"+s.id}>Was the date long enough to decide?</p>
          <div className="fidelity-options" role="group" aria-labelledby={"len-"+s.id}>
            {[["short","Too short"],["right","About right"],["long","Too long"]].map(([id,label])=>
              <button key={id} aria-pressed={answers.length===id} onClick={()=>setAnswers(({length,...rest})=>length===id?rest:{...rest,length:id})}>{label}</button>)}
          </div>
        </div>
        <details className="fidelity-extra">
          <summary>Review values, boundaries and trust</summary>
          {topics.map(([key,title])=><label key={key}>{title}
            <select value={answers[key] || ""} onChange={e=>setAnswers({...answers,[key]:e.target.value})}>
              <option value="">Skip</option>
              {ratings.map(([id,name])=><option value={id} key={id}>{name}</option>)}
              <option value="unsure">Can’t tell yet</option>
            </select>
          </label>)}
        </details>
        <p className="fine">Your match won’t see your answers. The team sees totals. {better.trim() ? "Your words wait in My twin. Your twin learns them only after you approve." : "Saving a review won’t change your twin."}</p>
        <button disabled={busy} className="btn primary" onClick={()=>perform(async()=>{
          await api("/scenes/"+s.id+"/representation","POST",{rating,line,...(rating!=="yes" && better.trim()?{note:better.trim()}:{}),answers:Object.fromEntries(Object.entries(answers).filter(([,v])=>v))});
          await (better.trim() ? load() : loadScenes());
          setBetter("");
          setEditing(false);
        })}>Save my review</button>
      </>}
    </> : <div role="status" className="review-saved"><strong>{ratings.find(([id])=>id===rating)?.[1]} · Review saved</strong>
      <button className="link" onClick={()=>setEditing(true)}>Edit review</button></div>}
    {concern && <div className="boundary-warning">You can stop future dates in Permissions. Use Report below if anything felt unsafe.
      <button className="link" onClick={()=>go("settings","permissions")}>Review permissions</button></div>}
    <VoiceChoice key={user?.studio?.voice_adjustment || "original"}/>
  </section>;
}
