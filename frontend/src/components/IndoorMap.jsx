import React, { useMemo } from 'react';

// Simple two-floor SVG map. Each room has an id matching `map_id` from the
// backend; setting `target` highlights the room and draws a route from the
// kiosk (the "you are here" star) to the destination.

const ROOMS = {
  // Ground floor (floor 0)
  reception:   { floor: 0, x: 220, y: 220, w: 120, h: 80, label: { en: 'Reception',   hi: 'रिसेप्शन', te: 'రిసెప్షన్', ta: 'வரவேற்பு' } },
  emergency:   { floor: 0, x:  20, y:  20, w: 160, h: 120, label: { en: 'Emergency',  hi: 'आपातकाल', te: 'ఎమర్జెన్సీ', ta: 'அவசரம்' }, danger: true },
  pharmacy:    { floor: 0, x: 380, y: 220, w: 110, h:  80, label: { en: 'Pharmacy',   hi: 'फार्मेसी', te: 'ఫార్మసీ', ta: 'மருந்தகம்' } },
  billing:     { floor: 0, x: 380, y: 110, w: 110, h:  80, label: { en: 'Billing',    hi: 'बिलिंग', te: 'బిల్లింగ్', ta: 'கட்டணம்' } },
  lab:         { floor: 0, x:  20, y: 220, w: 160, h:  80, label: { en: 'Lab',        hi: 'लैब', te: 'ల్యాబ్', ta: 'ஆய்வகம்' } },
  amenities:   { floor: 0, x: 220, y: 110, w: 120, h:  80, label: { en: 'Cafe / ATM', hi: 'कैफ़े / एटीएम', te: 'కేఫ్ / ATM', ta: 'கஃபே / ATM' } },
  // First floor
  opd:         { floor: 1, x:  40, y:  40, w: 220, h: 110, label: { en: 'General OPD',     hi: 'जनरल ओपीडी', te: 'జనరల్ OPD', ta: 'பொது ஓபிடி' } },
  specialty:   { floor: 1, x: 290, y:  40, w: 200, h: 110, label: { en: 'Specialty OPD',   hi: 'विशेषज्ञ ओपीडी', te: 'స్పెషాలిటీ OPD', ta: 'நிபுண ஓபிடி' } },
  radiology:   { floor: 1, x:  40, y: 180, w: 220, h: 100, label: { en: 'Radiology',       hi: 'रेडियोलॉजी', te: 'రేడియాలజీ', ta: 'கதிரியக்கவியல்' } },
  pharmacy_f1: { floor: 1, x: 290, y: 180, w: 200, h: 100, label: { en: 'Sub-Pharmacy',    hi: 'उप फार्मेसी', te: 'సబ్-ఫార్మసీ', ta: 'துணை மருந்தகம்' } },
  // Second floor
  wards:       { floor: 2, x:  40, y:  40, w: 450, h: 100, label: { en: 'Inpatient Wards', hi: 'इनपेशेंट वार्ड', te: 'ఇన్‌పేషెంట్ వార్డులు', ta: 'உள்நோயாளர் வார்டுகள்' } },
  icu:         { floor: 2, x:  40, y: 170, w: 220, h: 110, label: { en: 'ICU',             hi: 'आईसीयू', te: 'ICU', ta: 'ICU' } },
  ot:          { floor: 2, x: 290, y: 170, w: 200, h: 110, label: { en: 'Operation Theatre', hi: 'ऑपरेशन थिएटर', te: 'ఆపరేషన్ థియేటర్', ta: 'அறுவை சிகிச்சை அரங்கம்' } },
};

// Map backend map_target values to ROOMS keys
const TARGET_ALIAS = {
  cardiology: 'specialty',
  orthopedics: 'specialty',
  neurology: 'wards',
  general_surgery: 'wards',
  ent: 'specialty',
  dermatology: 'specialty',
  pediatrics: 'specialty',
  opd: 'opd',
  wards: 'wards',
  pharmacy: 'pharmacy',
  billing: 'billing',
  lab: 'lab',
  amenities: 'amenities',
};

const KIOSK = { floor: 0, x: 280, y: 320 }; // "You are here" anchor

const FLOORS = [0, 1, 2];

const YOU_HERE = {
  en: 'You are here',
  hi: 'आप यहाँ',
  te: 'మీరు ఇక్కడ',
  ta: 'நீங்கள் இங்கே',
};

const FLOOR_LABEL = {
  en: (f) => f === 0 ? 'Ground Floor' : `Floor ${f}`,
  hi: (f) => f === 0 ? 'भूतल' : `मंज़िल ${f}`,
  te: (f) => f === 0 ? 'గ్రౌండ్ ఫ్లోర్' : `${f}వ అంతస్తు`,
  ta: (f) => f === 0 ? 'நிலத்தளம்' : `தளம் ${f}`,
};

function resolveTarget(target) {
  if (!target) return null;
  const key = target.toLowerCase();
  if (ROOMS[key]) return key;
  if (TARGET_ALIAS[key]) return TARGET_ALIAS[key];
  return null;
}

function targetFloor(roomKey) {
  if (!roomKey || !ROOMS[roomKey]) return 0;
  return ROOMS[roomKey].floor;
}

function center(room) {
  return { x: room.x + room.w / 2, y: room.y + room.h / 2 };
}

function routePath(roomKey) {
  if (!roomKey || !ROOMS[roomKey]) return null;
  const room = ROOMS[roomKey];
  if (room.floor !== 0) {
    return `M ${KIOSK.x} ${KIOSK.y} L 340 320 L 340 270 L 280 270 L 280 220`;
  }
  const c = center(room);
  return `M ${KIOSK.x} ${KIOSK.y} L 280 270 L ${c.x} 270 L ${c.x} ${c.y}`;
}

export default function IndoorMap({ target, lang, label }) {
  const roomKey = useMemo(() => resolveTarget(target), [target]);
  const tFloor = targetFloor(roomKey);
  const floorLabel = FLOOR_LABEL[lang] || FLOOR_LABEL.en;

  return (
    <div className="map">
      <div className="map__title">{label}</div>
      <div className="map__floors">
        {FLOORS.map((f) => {
          const isActive = f === tFloor && roomKey !== null;
          return (
            <div key={f} className={`map__floor${isActive ? ' map__floor--active' : ''}`}>
              <div className="map__floor-label">{floorLabel(f)}</div>
              <svg viewBox="0 0 510 360" className="map__svg" aria-hidden>
                <rect x="2" y="2" width="506" height="356" rx="8" className="map__bg" />
                {Object.entries(ROOMS)
                  .filter(([, r]) => r.floor === f)
                  .map(([id, r]) => {
                    const highlight = id === roomKey;
                    const cls = `map__room${r.danger ? ' map__room--danger' : ''}${highlight ? ' map__room--target' : ''}`;
                    return (
                      <g key={id}>
                        <rect x={r.x} y={r.y} width={r.w} height={r.h} rx="6" className={cls} />
                        <text
                          x={r.x + r.w / 2}
                          y={r.y + r.h / 2 + 4}
                          textAnchor="middle"
                          className="map__room-label"
                        >
                          {r.label[lang] || r.label.en}
                        </text>
                      </g>
                    );
                  })}
                {f === 0 && (
                  <g>
                    <circle cx={KIOSK.x} cy={KIOSK.y} r="10" className="map__kiosk" />
                    <text x={KIOSK.x} y={KIOSK.y + 28} textAnchor="middle" className="map__kiosk-label">
                      {YOU_HERE[lang] || YOU_HERE.en}
                    </text>
                  </g>
                )}
                {f === 0 && roomKey && (
                  <path d={routePath(roomKey)} className="map__route" fill="none" />
                )}
              </svg>
            </div>
          );
        })}
      </div>
    </div>
  );
}
