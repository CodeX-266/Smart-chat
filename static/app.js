/* ═══════════════════════════════════════════════════════
   Smart Chat — app.js
   WebSocket client logic (Socket.IO)
═══════════════════════════════════════════════════════ */

(function () {
  "use strict";

  // ── DOM refs ──────────────────────────────────────────
  const joinScreen      = document.getElementById("join-screen");
  const chatScreen      = document.getElementById("chat-screen");
  const usernameInput   = document.getElementById("username-input");
  const joinBtn         = document.getElementById("join-btn");
  const joinError       = document.getElementById("join-error");

  const msgInput        = document.getElementById("msg-input");
  const sendBtn         = document.getElementById("send-btn");
  const messagesArea    = document.getElementById("messages");
  const userListEl      = document.getElementById("user-list");
  const packetLogs      = document.getElementById("packet-logs");
  const networkBanner   = document.getElementById("network-banner");
  const analyzerPanel   = document.getElementById("analyzer-panel");
  const analyzerToggle  = document.getElementById("analyzer-toggle");
  const statsBtn        = document.getElementById("stats-btn");
  const statsPanel      = document.getElementById("stats-panel");
  const clearLogsBtn    = document.getElementById("clear-logs-btn");
  const statusDot       = document.getElementById("status-dot");
  const statusText      = document.getElementById("status-text");

  const videoCallBtn    = document.getElementById("video-call-btn");
  const videoOverlay    = document.getElementById("video-overlay");
  const incomingCallModal = document.getElementById("incoming-call-modal");
  const localVideo      = document.getElementById("local-video");
  const remoteVideo     = document.getElementById("remote-video");
  const acceptCallBtn   = document.getElementById("accept-call-btn");
  const rejectCallBtn   = document.getElementById("reject-call-btn");
  const endCallBtn      = document.getElementById("end-call-btn");
  const callerNameEl    = document.getElementById("caller-name");
  const callerAvatarEl  = document.getElementById("caller-avatar");

  const statMessages    = document.getElementById("stat-messages");
  const statBytes       = document.getElementById("stat-bytes");
  const statLatency     = document.getElementById("stat-latency");
  const statOnline      = document.getElementById("stat-online");
  const statTopUser     = document.getElementById("stat-top-user");

  // ── State ─────────────────────────────────────────────
  let socket = null;
  let myUsername = "";
  let selectedRecipient = null; // null = General chat
  let analyzerOpen = true;
  let statsOpen = false;

  // ── WebRTC State ───────────────────────────────────────
  let peerConnection = null;
  let localStream = null;
  let callActive = false;
  let currentCallPartner = null;

  const rtcConfig = {
    iceServers: [{ urls: "stun:stun.l.google.com:19302" }]
  };
  
  let statsInterval = null;
  let prevStats = {
    timestamp: 0,
    packets: 0,
    bytes: 0
  };

  // ── Chat State ─────────────────────────────────────────
  const chatHistory = { "general": [] };
  const unreadCounts = {};
  const notifySound = new Audio("https://cdn.pixabay.com/audio/2022/03/15/audio_731456be62.mp3"); // subtle notification sound

  // ── Colour palette for avatar initials ───────────────
  const COLOURS = [
    ["#818cf8","#6366f1"], ["#38bdf8","#0ea5e9"],
    ["#34d399","#10b981"], ["#f87171","#ef4444"],
    ["#a78bfa","#8b5cf6"], ["#fbbf24","#f59e0b"],
  ];
  function colourFor(name) {
    let h = 0;
    for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) & 0xffffffff;
    const [a, b] = COLOURS[Math.abs(h) % COLOURS.length];
    return `linear-gradient(135deg,${a},${b})`;
  }

  // ── Format bytes ──────────────────────────────────────
  function fmtBytes(n) {
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(2) + " MB";
  }

  // ═══════════════════════════════════
  // JOIN FLOW
  // ═══════════════════════════════════
  joinBtn.addEventListener("click", doJoin);
  usernameInput.addEventListener("keydown", e => { if (e.key === "Enter") doJoin(); });

  function doJoin() {
    const name = usernameInput.value.trim();
    if (!name) { showJoinError("Please enter a username."); return; }
    if (name.length > 24) { showJoinError("Username too long (max 24 chars)."); return; }

    // Disable inputs while connecting
    joinBtn.disabled = true;
    usernameInput.disabled = true;
    joinError.classList.add("hidden");

    myUsername = name;
    initSocket();
  }

  function showJoinError(msg) {
    joinError.textContent = msg;
    joinError.classList.remove("hidden");
    joinBtn.disabled = false;
    usernameInput.disabled = false;
  }

  // ═══════════════════════════════════
  // SOCKET.IO SETUP
  // ═══════════════════════════════════
  function initSocket() {
    socket = io({ transports: ["websocket"] });

    socket.on("connect", () => {
      setStatus("connected", "Connected");
      // Send join handshake
      socket.emit("join", { username: myUsername });
    });

    socket.on("disconnect", () => {
      setStatus("disconnected", "Disconnected");
      appendSystem("⚠ Lost connection to server.");
    });

    socket.on("connect_error", () => {
      showJoinError("Could not reach server. Is web_server.py running?");
      joinBtn.disabled = false;
      usernameInput.disabled = false;
    });

    // ── Server events ──────────────────────────────────
    socket.on("welcome", data => {
      // Switch to chat screen
      joinScreen.classList.remove("active");
      joinScreen.classList.add("hidden");
      chatScreen.classList.remove("hidden");
      chatScreen.classList.add("active");

      appendSystem(data.message);
      renderUserList(data.online);
      msgInput.focus();
    });

    socket.on("error", data => {
      showJoinError(data.message);
      if (socket) socket.disconnect();
    });

    socket.on("system_message", data => {
      appendSystem(data.content);
    });

    socket.on("chat_message", data => {
      const isPrivate = !!data.is_private;
      const isOutgoing = data.sender === myUsername;
      
      // Determine the 'room' (storage ID)
      let room = "general";
      if (isPrivate) {
        room = isOutgoing ? data.target : data.sender;
      }
      
      // Store in history
      if (!chatHistory[room]) chatHistory[room] = [];
      chatHistory[room].push(data);
      
      // If we are currently in this chat room, show it
      const currentRoom = selectedRecipient || "general";
      if (room === currentRoom) {
        appendMessage(data.sender, data.content, isOutgoing, true, isPrivate, data.target);
      } else {
        // Otherwise, mark as unread
        unreadCounts[room] = (unreadCounts[room] || 0) + 1;
        updateUnreadUI(room);
      }
      
      // Play sound for incoming messages
      if (!isOutgoing) {
        notifySound.cloneNode(true).play().catch(e => console.log("Sound blocked by browser policy until user clicks once."));
      }
    });

    socket.on("packet_log", data => {
      appendLog(data);
    });

    socket.on("stats", data => {
      updateStats(data);
    });

    socket.on("warning", data => {
      flashBanner(data.message, "congestion");
      appendSystem(`⚠ ${data.message}`);
    });

    socket.on("network_event", data => {
      if (data.type === "rto") {
        flashBanner(
          `📦 Packet lost! Simulating TCP RTO — retransmitting in ${data.delay}s…`,
          "rto"
        );
      } else if (data.type === "congestion") {
        flashBanner(
          `🔴 Network congestion detected — adding ${data.delay}s delay`,
          "congestion"
        );
      }
    });

    socket.on("user_list", data => {
      renderUserList(data.users);
    });

    // ── WebRTC Signaling Listeners ─────────────────────
    socket.on("incoming_call", async data => {
      if (callActive) return; // Busy
      currentCallPartner = data.from;
      callerNameEl.textContent = data.from;
      callerAvatarEl.textContent = data.from.charAt(0).toUpperCase();
      callerAvatarEl.style.background = colourFor(data.from);
      incomingCallModal.classList.remove("hidden");
      
      // Store the offer for when we accept
      incomingCallModal._offer = data.offer;
    });

    socket.on("call_accepted", async data => {
      console.log("Call accepted by", data.from);
      await peerConnection.setRemoteDescription(new RTCSessionDescription(data.answer));
    });

    socket.on("ice_candidate", async data => {
      try {
        if (peerConnection) await peerConnection.addIceCandidate(new RTCIceCandidate(data.candidate));
      } catch (e) { console.error("Error adding ice candidate", e); }
    });

    socket.on("call_ended", () => {
      closeVideoCall();
    });
  }

  // ═══════════════════════════════════
  // SENDING MESSAGES
  // ═══════════════════════════════════
  sendBtn.addEventListener("click", sendMessage);
  msgInput.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });

  function sendMessage() {
    if (!socket || !socket.connected) return;
    const content = msgInput.value.trim();
    if (!content) return;
    
    socket.emit("message", { content, recipient: selectedRecipient });
    msgInput.value = "";
    msgInput.focus();
  }

  // ═══════════════════════════════════
  // UI HELPERS
  // ═══════════════════════════════════

  /** Append a chat message bubble */
  function appendMessage(sender, content, isOutgoing, isEncrypted, isPrivate = false, target = null) {
    const wrapper = document.createElement("div");
    wrapper.className = `msg ${isOutgoing ? "outgoing" : "incoming"}`;
    if (isPrivate) wrapper.classList.add("private");

    const timestamp = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    const encTag = isEncrypted
      ? `<span class="enc-tag">🔐 AES</span>`
      : `<span class="enc-tag plain">🔓 OPEN</span>`;
      
    let metaLabel = isOutgoing ? "" : `<span>${escHtml(sender)}</span>`;
    if (isPrivate) {
      if (isOutgoing) metaLabel = `<span>To @${escHtml(target)}</span>`;
      else metaLabel = `<span>From @${escHtml(sender)}</span>`;
    }

    wrapper.innerHTML = `
      <div class="msg-meta">
        ${metaLabel}
        ${encTag}
        <span>${timestamp}</span>
      </div>
      <div class="msg-bubble">${escHtml(content)}</div>
    `;
    messagesArea.appendChild(wrapper);
    scrollToBottom();
  }

  /** Append a system / info message */
  function appendSystem(text) {
    const wrapper = document.createElement("div");
    wrapper.className = "msg system";
    wrapper.innerHTML = `<div class="msg-bubble">${escHtml(text)}</div>`;
    messagesArea.appendChild(wrapper);
    scrollToBottom();
  }

  /** Append a packet log entry to the analyzer panel */
  function appendLog(log) {
    const entry = document.createElement("div");

    let cls = "log-entry";
    if (log.packet_lost) cls += " rto";
    else if (log.encrypted) cls += " encrypted";
    else if (log.type === "VIDEO") cls += " video";
    else cls += " plain";

    const secLabel  = log.encrypted  ? `<span class="log-val green">🔐 AES</span>` : `<span class="log-val amber">🔓 OPEN</span>`;
    const lostLabel = log.packet_lost
      ? `<div class="log-row"><span class="log-key">RTO Delay</span><span class="log-val red">${log.rto_delay}s</span></div>`
      : "";
    const congLabel = log.congestion_delay > 0
      ? `<div class="log-row"><span class="log-key">Congestion</span><span class="log-val amber">+${log.congestion_delay.toFixed(2)}s</span></div>`
      : "";
    const cipherRow = log.ciphertext_preview
      ? `<div class="cipher-preview">${escHtml(log.ciphertext_preview)}</div>`
      : "";

    entry.className = cls;
    entry.innerHTML = `
      <div class="log-row">
        <span class="log-val indigo">[${log.timestamp}] ${log.direction} ${escHtml(log.sender)}</span>
        ${secLabel}
      </div>
      <div class="log-row">
        <span class="log-key">Type</span>
        <span class="log-val">${log.type}</span>
      </div>
      <div class="log-row">
        <span class="log-key">Size</span>
        <span class="log-val blue">${log.size} bytes</span>
      </div>
      <div class="log-row">
        <span class="log-key">Avg Latency</span>
        <span class="log-val green">${log.latency} ms</span>
      </div>
      ${lostLabel}
      ${congLabel}
      ${log.jitter ? `<div class="log-row"><span class="log-key">Jitter</span><span class="log-val purple">${log.jitter}ms</span></div>` : ""}
      ${cipherRow}
    `;

    packetLogs.insertBefore(entry, packetLogs.firstChild); // newest on top
    // cap at 60 entries
    while (packetLogs.children.length > 60) {
      packetLogs.removeChild(packetLogs.lastChild);
    }
  }

  /** Render the online users sidebar */
  function renderUserList(users) {
    userListEl.innerHTML = "";
    (users || []).forEach(name => {
      if (name === myUsername) return; // Don't show self in DM list

      const li = document.createElement("li");
      li.className = "user-item";
      if (selectedRecipient === name) li.classList.add("active");
      
      li.innerHTML = `
        <div class="user-avatar" style="background:${colourFor(name)}">${name.charAt(0).toUpperCase()}</div>
        <span class="user-name">${escHtml(name)}</span>
      `;
      
      li.onclick = () => selectChat(name);
      userListEl.appendChild(li);
      
      // If unread, add a dot
      if (unreadCounts[name]) {
        const dot = document.createElement("span");
        dot.className = "unread-dot";
        li.appendChild(dot);
      }
    });
  }

  function updateUnreadUI(room) {
    // If it's general, handle separately
    if (room === "general") {
      const g = document.getElementById("general-channel");
      if (g) {
        let dot = g.querySelector(".unread-dot");
        if (!dot) { dot = document.createElement("span"); dot.className = "unread-dot"; g.appendChild(dot); }
      }
    } else {
      // Re-render sidebar to show dots
      const users = [...document.querySelectorAll(".user-item")];
      users.forEach(el => {
        const name = el.querySelector(".user-name")?.textContent;
        if (name === room) {
          let dot = el.querySelector(".unread-dot");
          if (!dot) { dot = document.createElement("span"); dot.className = "unread-dot"; el.appendChild(dot); }
        }
      });
    }
  }

  function selectChat(recipient) {
    selectedRecipient = recipient;
    const room = recipient || "general";

    // Clear unread
    unreadCounts[room] = 0;
    
    // Update UI
    document.querySelectorAll(".user-item").forEach(el => el.classList.remove("active"));
    const generalBtn = document.getElementById("general-channel");
    
    // Clear chat area
    messagesArea.innerHTML = "";
    
    if (recipient === null) {
      generalBtn.classList.add("active");
      const dot = generalBtn.querySelector(".unread-dot");
      if (dot) dot.remove();
      
      document.getElementById("chat-target").textContent = "# general";
      document.getElementById("chat-desc").textContent = "End-to-end encrypted · Packet analytics active";
      msgInput.placeholder = "Type a message… (AES encrypted)";
    } else {
      generalBtn.classList.remove("active");
      // Find the user-item and mark active
      document.querySelectorAll(".user-item").forEach(el => {
        const name = el.querySelector(".user-name")?.textContent;
        if (name === recipient) {
           el.classList.add("active");
           const dot = el.querySelector(".unread-dot");
           if (dot) dot.remove();
        }
      });
      document.getElementById("chat-target").textContent = "@ " + recipient;
      document.getElementById("chat-desc").textContent = "Private Session · Secure P2P";
      msgInput.placeholder = `Message @${recipient}…`;
      videoCallBtn.classList.remove("hidden");
    }

    // Render history
    const history = chatHistory[room] || [];
    history.forEach(data => {
      appendMessage(data.sender, data.content, data.sender === myUsername, true, !!data.is_private, data.target);
    });

    msgInput.focus();
  }

  // General channel click
  document.getElementById("general-channel").onclick = () => selectChat(null);

  /** Update stats panel numbers */
  function updateStats(s) {
    if (!s) return;
    statMessages.textContent = s.total_messages ?? 0;
    statBytes.textContent    = fmtBytes(s.total_bytes ?? 0);
    statLatency.textContent  = (s.avg_latency ?? 0) + " ms";
    statOnline.textContent   = s.online_count ?? 0;
    statTopUser.textContent  = s.top_user ?? "—";
  }

  /** Flash the network event banner briefly */
  function flashBanner(msg, type) {
    networkBanner.textContent = msg;
    networkBanner.className   = `network-banner ${type}`;
    networkBanner.classList.remove("hidden");
    clearTimeout(networkBanner._timer);
    networkBanner._timer = setTimeout(() => {
      networkBanner.classList.add("hidden");
    }, 4000);
  }

  function setStatus(state, label) {
    statusDot.className  = "status-dot " + state;
    statusText.textContent = label;
  }

  function scrollToBottom() {
    messagesArea.scrollTop = messagesArea.scrollHeight;
  }

  function escHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // ═══════════════════════════════════
  // TOOLBAR BUTTONS
  // ═══════════════════════════════════

  // Toggle analyzer panel
  analyzerToggle.addEventListener("click", () => {
    analyzerOpen = !analyzerOpen;
    analyzerPanel.classList.toggle("collapsed", !analyzerOpen);
    analyzerToggle.classList.toggle("active", analyzerOpen);
    // hide stats if panel closes
    if (!analyzerOpen) { statsOpen = false; statsPanel.classList.add("hidden"); }
  });

  // Toggle stats sub-panel inside analyzer
  statsBtn.addEventListener("click", () => {
    if (!analyzerOpen) {
      // open analyzer first
      analyzerOpen = true;
      analyzerPanel.classList.remove("collapsed");
      analyzerToggle.classList.add("active");
    }
    statsOpen = !statsOpen;
    statsPanel.classList.toggle("hidden", !statsOpen);
    statsBtn.classList.toggle("active", statsOpen);
    if (statsOpen && socket) socket.emit("get_stats");
  });

  // Clear log entries
  clearLogsBtn.addEventListener("click", () => {
    packetLogs.innerHTML = "";
  });

  // Mark analyzer as active by default
  analyzerToggle.classList.add("active");

  // ═══════════════════════════════════
  // WEBRTC LOGIC
  // ═══════════════════════════════════

  videoCallBtn.onclick = () => startVideoCall(selectedRecipient);

  async function startVideoCall(targetUser) {
    if (!targetUser) return;
    callActive = true;
    currentCallPartner = targetUser;
    videoOverlay.classList.remove("hidden");

    await setupMedia();
    createPeerConnection(targetUser);

    const offer = await peerConnection.createOffer();
    await peerConnection.setLocalDescription(offer);

    socket.emit("call_user", { to: targetUser, offer: offer });
  }

  acceptCallBtn.onclick = async () => {
    const offer = incomingCallModal._offer;
    incomingCallModal.classList.add("hidden");
    videoOverlay.classList.remove("hidden");
    callActive = true;

    await setupMedia();
    createPeerConnection(currentCallPartner);

    await peerConnection.setRemoteDescription(new RTCSessionDescription(offer));
    const answer = await peerConnection.createAnswer();
    await peerConnection.setLocalDescription(answer);

    socket.emit("make_answer", { to: currentCallPartner, answer: answer });
  };

  rejectCallBtn.onclick = () => {
    incomingCallModal.classList.add("hidden");
    socket.emit("end_call", { to: currentCallPartner });
    currentCallPartner = null;
  };

  endCallBtn.onclick = () => {
    socket.emit("end_call", { to: currentCallPartner });
    closeVideoCall();
  };

  async function setupMedia() {
    try {
      localStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      localVideo.srcObject = localStream;
    } catch (e) {
      alert("Could not access camera/mic: " + e.message);
      closeVideoCall();
    }
  }

  function createPeerConnection(targetUser) {
    peerConnection = new RTCPeerConnection(rtcConfig);

    // Add local tracks to the connection
    localStream.getTracks().forEach(track => peerConnection.addTrack(track, localStream));

    // Handle incoming remote track
    peerConnection.ontrack = event => {
      remoteVideo.srcObject = event.streams[0];
    };

    // Handle ICE candidates
    peerConnection.onicecandidate = event => {
      if (event.candidate) {
        socket.emit("ice_candidate", { to: targetUser, candidate: event.candidate });
      }
    };

    // Start Real-Time Monitoring
    if (statsInterval) clearInterval(statsInterval);
    prevStats = { timestamp: Date.now(), packets: 0, bytes: 0 };
    statsInterval = setInterval(() => pollWebRTCStats(targetUser), 2000);
  }

  async function pollWebRTCStats(targetUser) {
    if (!peerConnection || !callActive) return;
    
    try {
      const stats = await peerConnection.getStats();
      let inbound = null;
      let remoteCandidate = null;

      stats.forEach(report => {
          if (report.type === "inbound-rtp" && report.kind === "video") inbound = report;
          if (report.type === "remote-candidate-pair") remoteCandidate = report;
      });

      if (inbound) {
          const now = Date.now();
          const dt = (now - prevStats.timestamp) / 1000;
          const packets = (inbound.packetsReceived - prevStats.packets);
          const bytes = (inbound.bytesReceived - prevStats.bytes);
          const bitrate = ((bytes * 8) / (dt * 1024)).toFixed(1); // Kbps
          
          appendLog({
              timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
              direction: "←",
              sender: targetUser,
              type: "VIDEO",
              size: bytes,
              latency: remoteCandidate ? Math.round(remoteCandidate.currentRoundTripTime * 500) : 0, // RTT in ms
              jitter: Math.round(inbound.jitter * 1000), // ms
              encrypted: true,
              ciphertext_preview: `Real-time P2P: ${bitrate} Kbps | ${packets} pkts`
          });

          prevStats = { timestamp: now, packets: inbound.packetsReceived, bytes: inbound.bytesReceived };
      }
    } catch (e) { console.error("Stats error", e); }
  }

  function closeVideoCall() {
    callActive = false;
    if (statsInterval) { clearInterval(statsInterval); statsInterval = null; }
    videoOverlay.classList.add("hidden");
    incomingCallModal.classList.add("hidden");
    
    if (localStream) {
      localStream.getTracks().forEach(track => track.stop());
      localStream = null;
    }
    if (peerConnection) {
      peerConnection.close();
      peerConnection = null;
    }
    currentCallPartner = null;
  }

})();
