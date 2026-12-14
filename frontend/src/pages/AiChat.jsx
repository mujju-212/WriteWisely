import React, { useState, useRef } from 'react';
import { api } from '../services/api';

function AiChat() {
  const [messages, setMessages] = useState([
    { type: 'ai', text: 'How can I help you refine your writing today?' }
  ]);
  const [chatInput, setChatInput] = useState('');
  const [showHistory, setShowHistory] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const chatBoxRef = useRef(null);

  const sendMessage = async () => {
    if (!chatInput.trim() || isLoading) return;
    
    const userMessage = chatInput;
    setMessages([...messages, { type: 'user', text: userMessage }]);
    setChatInput('');
    setIsLoading(true);
    
    try {
      const response = await api.sendMessage(userMessage);
      const aiResponse = response.response || response.message || 'I understand. Keep writing to improve.';
      
      setMessages(prev => [...prev, { type: 'ai', text: aiResponse }]);
    } catch (error) {
      console.error('Error sending message:', error);
      setMessages(prev => [...prev, { type: 'ai', text: 'Sorry, I encountered an error. Please try again.' }]);
    } finally {
      setIsLoading(false);
      if (chatBoxRef.current) {
        chatBoxRef.current.scrollTop = chatBoxRef.current.scrollHeight;
      }
    }
  };

  const handleFileUpload = (e) => {
    const file = e.target.files[0];
    if (file) {
      setMessages([...messages, { type: 'file', text: file.name }]);
    }
  };

  return (
    <div className="animate-view flex h-full bg-[var(--ww-surface)] rounded-xl shadow-xl border border-[var(--ww-border)] overflow-hidden relative min-h-[500px]">
      <div className="flex-1 flex flex-col min-w-0">
        <div className="p-6 border-b flex justify-between items-center bg-[var(--ww-surface)]">
          <div className="flex items-center gap-4">
            <div className="w-10 h-10 bg-[var(--ww-ink)] text-[var(--ww-ground)] text-white rounded-xl flex items-center justify-center shadow-lg"><i className="fa-solid fa-robot"></i></div>
            <p className="font-bold text-slate-200">AI Assistant</p>
          </div>
          <button onClick={() => setShowHistory(!showHistory)} className="text-xs font-bold bg-[var(--ww-surface)] border border-[var(--ww-border)] px-5 py-2.5 rounded-xl text-indigo-600 hover:bg-indigo-50 transition shadow-sm">Show History</button>
        </div>
        
        <div ref={chatBoxRef} className="flex-1 p-8 space-y-6 overflow-y-auto bg-[var(--ww-ground)]/40">
          {messages.map((msg, i) => (
            <div key={i} className={`flex ${msg.type === 'user' ? 'justify-end' : ''}`}>
              {msg.type === 'file' ? (
                <div className="bg-[var(--ww-ink)] text-[var(--ww-ground)]/30 border border-indigo-500/50 text-indigo-200 p-4 rounded-3xl rounded-br-none text-sm max-w-md flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full bg-[var(--ww-ink)] text-[var(--ww-ground)]/50 flex items-center justify-center text-indigo-300 shadow-sm shrink-0">
                    <i className="fa-solid fa-file-arrow-up"></i>
                  </div>
                  <div className="overflow-hidden">
                    <p className="font-bold text-xs text-indigo-300 uppercase tracking-wider mb-0.5">File Attached</p>
                    <p className="truncate font-medium text-indigo-100">{msg.text}</p>
                  </div>
                </div>
              ) : (
                <div className={`p-5 rounded-3xl text-sm max-w-md ${msg.type === 'user' ? 'bg-[var(--ww-ink)] text-[var(--ww-ground)] text-white rounded-br-none' : 'bg-[var(--ww-surface)] rounded-bl-none shadow-sm'}`}>
                  {msg.text}
                </div>
              )}
            </div>
          ))}
        </div>
        
        <div className="p-6 border-t flex gap-3 bg-[var(--ww-surface)] items-center">
          <input type="file" id="fileUpload" className="hidden" onChange={handleFileUpload} />
          <button onClick={() => document.getElementById('fileUpload').click()} className="w-12 h-12 rounded-2xl bg-slate-700 text-slate-400 hover:bg-indigo-50 hover:text-indigo-600 transition flex items-center justify-center shrink-0" title="Upload File">
            <i className="fa-solid fa-paperclip text-lg"></i>
          </button>

          <input type="text" placeholder="Type here..." value={chatInput} onChange={(e) => setChatInput(e.target.value)} onKeyPress={(e) => e.key === 'Enter' && !isLoading && sendMessage()} className="flex-1 bg-slate-700 border-none rounded-2xl h-12 px-6 outline-none text-sm text-slate-100 placeholder-slate-500" disabled={isLoading} />
          <button onClick={sendMessage} disabled={isLoading} className="w-12 h-12 rounded-2xl bg-[var(--ww-ink)] text-[var(--ww-ground)] text-white shadow-lg flex items-center justify-center shrink-0 hover:bg-indigo-700 transition disabled:opacity-50"><i className="fa-solid fa-paper-plane"></i></button>
        </div>
      </div>
      
      <div className={`w-80 border-l border-[var(--ww-border)] bg-[var(--ww-ground)] history-panel ${showHistory ? '' : 'history-hidden'} h-full flex flex-col z-30 overflow-y-auto`}>
        <div className="p-6 border-b bg-[var(--ww-surface)] flex justify-between items-center sticky top-0">
          <h3 className="font-bold text-xs uppercase text-slate-400">History</h3>
          <button onClick={() => setShowHistory(false)} className="text-slate-400 hover:text-rose-500"><i className="fa-solid fa-xmark"></i></button>
        </div>
        <div className="p-4 space-y-3">
          <div className="p-4 bg-[var(--ww-surface)] rounded-2xl border border-[var(--ww-border)] cursor-pointer hover:border-indigo-400 transition">
            <p className="text-xs font-bold text-indigo-600 mb-1">March 26</p>
            <p className="text-sm text-slate-400 truncate font-medium">Proposal Tone Draft</p>
          </div>
          <div className="p-4 bg-[var(--ww-surface)] rounded-2xl border border-[var(--ww-border)] cursor-pointer hover:border-indigo-400 transition">
            <p className="text-xs font-bold text-indigo-600 mb-1">March 25</p>
            <p className="text-sm text-slate-400 truncate font-medium">Email Template Review</p>
          </div>
          <div className="p-4 bg-[var(--ww-surface)] rounded-2xl border border-[var(--ww-border)] cursor-pointer hover:border-indigo-400 transition">
            <p className="text-xs font-bold text-indigo-600 mb-1">March 24</p>
            <p className="text-sm text-slate-400 truncate font-medium">Blog Post Outline</p>
          </div>
        </div>
      </div>
    </div>
  );
}

export default AiChat;
