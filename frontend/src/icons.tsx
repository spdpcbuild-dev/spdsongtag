import React from 'react';

/** Original SPDsongtag glyphs: grooves, sleeves, waveforms and studio controls.
 * All shapes are vector geometry, decorative to their adjacent accessible labels.
 */
type IconProps = {size?: number; strokeWidth?: number; className?: string};
const glyph = (name:string, art:React.ReactNode) =>
 function SpdIcon({size=24,strokeWidth=1.8,className=''}:IconProps){
  return <svg className={'spd-icon spd-'+name+' '+className} width={size} height={size} viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{art}</svg>;
 };
const soft={className:'icon-wash',fill:'currentColor',stroke:'none'};
const tint={className:'icon-tint'};
export const LayoutDashboard=glyph('studio',<><rect x="3.5" y="5" width="25" height="22" rx="4" {...soft}/><rect x="3.5" y="5" width="25" height="22" rx="4"/><path d="M7.5 10h17M9 14v8m5-8v8m4-8v8m5-8v8"/><path d="M7 17h4m1 3h4m1-4h3m1 3h4" strokeWidth="2.7" {...tint}/></>);
export const LibraryBig=glyph('sleeves',<><path d="M4.5 7.5h15v19h-15z" {...soft}/><rect x="4" y="5.5" width="14.5" height="21" rx="2.5"/><path d="m20.5 7 4.6-.9 4.1 18.4-5.3 1.1z"/><circle cx="11.25" cy="14" r="4.3" {...tint}/><circle cx="11.25" cy="14" r="1.25" fill="currentColor" stroke="none"/><path d="M8 22h6"/></>);
export const CircleHelp=glyph('audit',<><circle cx="13.5" cy="13.5" r="9.5" {...soft}/><circle cx="13.5" cy="13.5" r="9.5"/><path d="M7.7 13.5a5.8 5.8 0 0 1 5.8-5.8m-5.8 5.8a5.8 5.8 0 0 0 5.8 5.8"/><circle cx="13.5" cy="13.5" r="1.55" {...tint}/><path d="m20.5 20.5 7.2 7.2" strokeWidth="3" {...tint}/><path d="M24.5 4.5v5M22 7h5" {...tint}/></>);
export const AlertTriangle=glyph('wave-alert',<><rect x="3.5" y="6" width="25" height="20" rx="3.5" {...soft}/><rect x="3.5" y="6" width="25" height="20" rx="3.5"/><path d="M6.5 16h3l2.5-6 3.8 12 3.3-7h2"/><path d="M24.5 11v6.2m0 4h.01" strokeWidth="2.5" {...tint}/></>);
export const ListTodo=glyph('queue',<><rect x="4.5" y="6" width="18" height="20" rx="3" {...soft}/><rect x="4.5" y="6" width="18" height="20" rx="3"/><path d="M9 11h7m-7 5h9m-9 5h5"/><path d="M26 7v12m-3 3 3 3 3-3" {...tint}/><circle cx="26" cy="7" r="1.2" fill="currentColor" stroke="none" {...tint}/></>);
export const History=glyph('archive',<><path d="M5 11a11.5 11.5 0 1 1-1 7" {...soft}/><path d="M5 11a11.5 11.5 0 1 1-1 7M5 4v7h7"/><path d="M16 9v7l5 3" {...tint}/><path d="M11 23a8 8 0 0 1-3-5"/></>);
export const Settings=glyph('controls',<><rect x="4" y="5" width="24" height="22" rx="4" {...soft}/><rect x="4" y="5" width="24" height="22" rx="4"/><path d="M10 9v14m6-14v14m6-14v14"/><rect x="7.5" y="11" width="5" height="4" rx="1.4" fill="currentColor" stroke="none" {...tint}/><rect x="13.5" y="17" width="5" height="4" rx="1.4" fill="currentColor" stroke="none" {...tint}/><rect x="19.5" y="13" width="5" height="4" rx="1.4" fill="currentColor" stroke="none" {...tint}/></>);
export const Music=glyph('audio-file',<><path d="M7 3.5h12l6 6v19H7z" {...soft}/><path d="M7 3.5h12l6 6V27a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 7 27zM19 3.5v6h6"/><path d="M10.5 18h2l2-4.5 3 9 2.5-5h1.5" {...tint}/></>);
export const Disc3=glyph('record',<><circle cx="16" cy="16" r="12" {...soft}/><circle cx="16" cy="16" r="12"/><circle cx="16" cy="16" r="4.5" {...tint}/><circle cx="16" cy="16" r="1.1" fill="currentColor" stroke="none"/><path d="M7.8 16a8.2 8.2 0 0 1 8.2-8.2M24.2 16a8.2 8.2 0 0 1-8.2 8.2M10.7 16a5.3 5.3 0 0 1 2.4-4.4"/></>);
export const Check=glyph('verified-record',<><circle cx="13.5" cy="14" r="10" {...soft}/><circle cx="13.5" cy="14" r="10"/><path d="M7.5 14a6 6 0 0 1 6-6"/><circle cx="13.5" cy="14" r="2"/><path d="m18.7 23.2 3.5 3.5 7-8.1" strokeWidth="2.8" {...tint}/></>);
export const Folder=glyph('folder',<><path d="M3.5 9V7a2 2 0 0 1 2-2H12l3 4h11a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5.5a2 2 0 0 1-2-2z" {...soft}/><path d="M3.5 9V7a2 2 0 0 1 2-2H12l3 4h11a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5.5a2 2 0 0 1-2-2z"/><path d="M4 13h24m-15 6h6" {...tint}/></>);
export const Artist=glyph('artist',<><circle cx="16" cy="11" r="5" {...soft}/><circle cx="16" cy="11" r="5"/><path d="M6 27v-3a10 10 0 0 1 20 0v3M5 13v3m22-3v3" /><path d="M11 26v-4m10 4v-4" {...tint}/></>);
export const TagWrite=glyph('tag-write',<><path d="M4 6h12l12 12-10 10L4 14z" {...soft}/><path d="M4 6h12l12 12-10 10L4 14z"/><circle cx="10.5" cy="12" r="2"/><path d="m15 19 3 3 5-6" {...tint}/></>);
export const Lock=glyph('lock',<><rect x="6" y="14" width="20" height="14" rx="3" {...soft}/><rect x="6" y="14" width="20" height="14" rx="3"/><path d="M10 14V9a6 6 0 1 1 12 0v5m-6 5v4" {...tint}/></>);
export const ShieldWrite=glyph('shield-write',<><path d="m16 3 11 4v9c0 5.5-4.5 10.1-11 13-6.5-2.9-11-7.5-11-13V7z" {...soft}/><path d="m16 3 11 4v9c0 5.5-4.5 10.1-11 13-6.5-2.9-11-7.5-11-13V7z"/><path d="m10.5 16 4 4 7-8" strokeWidth="2.3" {...tint}/></>);
export const ScanLine=glyph('scan',<><path d="M4.5 12V6h6m11 0h6v6m0 8v6h-6m-11 0h-6v-6"/><path d="M8.5 16h4l2-5 3 10 2.3-5h4.2" {...tint}/></>);
export const Menu=glyph('menu',<><path d="M5 8h22M5 16h17M5 24h22"/><circle cx="26" cy="16" r="1" fill="currentColor" stroke="none" {...tint}/></>);
export const Sun=glyph('light',<><circle cx="16" cy="16" r="6.2" {...soft}/><circle cx="16" cy="16" r="6.2"/><path d="M16 3v3m0 20v3M3 16h3m20 0h3M7 7l2 2m14 14 2 2M7 25l2-2M23 9l2-2" {...tint}/></>);
export const Moon=glyph('dark',<><path d="M24.5 21.7a12 12 0 0 1-14.2-14.2A12 12 0 1 0 24.5 21.7Z" {...soft}/><path d="M24.5 21.7a12 12 0 0 1-14.2-14.2A12 12 0 1 0 24.5 21.7Z"/><path d="M21 5v7m-3.5-3.5h7" {...tint}/></>);
export const LogOut=glyph('exit',<><path d="M15 5H6v22h9M10 16h18m-6-6 6 6-6 6"/><path d="M6 5h9v22H6" {...soft}/></>);
export const Pause=glyph('pause',<><rect x="8" y="6" width="5.5" height="20" rx="1.5" fill="currentColor" stroke="none"/><rect x="18.5" y="6" width="5.5" height="20" rx="1.5" fill="currentColor" stroke="none"/></>);
export const Play=glyph('play',<><path d="M9 5.5 26 16 9 26.5z" fill="currentColor" stroke="none"/></>);
export const X=glyph('close',<path d="m8 8 16 16M24 8 8 24"/>);
export const ChevronRight=glyph('right',<path d="m12 7 9 9-9 9"/>);
export const RefreshCw=glyph('refresh',<><path d="M26 12a11 11 0 0 0-19-4l-3 4m0-7v7h7m-5 8a11 11 0 0 0 19 4l3-4m0 7v-7h-7"/><path d="M12 16h8" {...tint}/></>);
export const Search=glyph('search',<><circle cx="13.5" cy="13.5" r="8.5" {...soft}/><circle cx="13.5" cy="13.5" r="8.5"/><path d="m20 20 8 8" strokeWidth="2.4" {...tint}/></>);
export const ImageIcon=glyph('artwork',<><rect x="4" y="5" width="24" height="22" rx="3" {...soft}/><rect x="4" y="5" width="24" height="22" rx="3"/><circle cx="21" cy="11.5" r="2.6" {...tint}/><path d="m5 23 7-8 5 5 4-4 6 7" /></>);
export const Globe=glyph('catalog',<><circle cx="16" cy="16" r="12" {...soft}/><circle cx="16" cy="16" r="12"/><ellipse cx="16" cy="16" rx="5" ry="12"/><path d="M5 12h22M5 20h22" {...tint}/></>);
export const ArrowUp=glyph('up',<path d="M16 26V6m-8 8 8-8 8 8"/>);
export const ArrowDown=glyph('down',<path d="M16 6v20m-8-8 8 8 8-8"/>);
export const Trash2=glyph('trash',<><path d="M8 10h16l-1 17H9z" {...soft}/><path d="M8 10h16l-1 17H9zM5 10h22M12 10V5h8v5m-7 5v7m6-7v7"/></>);
export const Edit=glyph('edit',<><path d="m6 22 17-17 5 5-17 17H6z" {...soft}/><path d="m6 22 17-17 5 5-17 17H6zM20 8l5 5M6 27h20"/></>);
export const Save=glyph('save',<><path d="M5 5h19l3 3v19H5z" {...soft}/><path d="M5 5h19l3 3v19H5zM10 5v9h12V5M10 27v-9h12v9"/><path d="M17 8v3" {...tint}/></>);
export const VinylFile=({size=20}:{size?:number})=><svg className="vinyl-file" aria-hidden="true" width={size} height={size} viewBox="0 0 32 32" fill="none"><circle cx="16" cy="16" r="13" fill="currentColor"/><circle cx="16" cy="16" r="10" stroke="var(--record-line,currentColor)" strokeWidth="1.2"/><circle cx="16" cy="16" r="6.8" stroke="var(--record-line,currentColor)" strokeWidth="1.2"/><circle cx="16" cy="16" r="2" fill="var(--record-line,currentColor)"/></svg>;
export const CoverPlaceholder=({big=false}:{seed?:number;big?:boolean})=><span className={'cover cover-placeholder'+(big?' big':'')} aria-hidden="true"><VinylFile size={big?88:30}/></span>;
