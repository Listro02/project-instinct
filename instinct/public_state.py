"""Bounded public summaries for input v2; never reads an opponent roster or server."""
from __future__ import annotations
import copy
import json
import re
from poke_env.data import GenData

def ident(x): return re.sub('[^a-z0-9]','',x.lower())
def actor(x): return x[:2]+': '+x.split(': ',1)[1] if x.startswith(('p1','p2')) and ': ' in x else None

class PublicState:
    def __init__(self):
        self.turn=0; self.role=None; self.active={}; self.details={}; self.abilities={}
        self.pp={}; self.initialized=False; self.beginning_seen=False; self.moves={}; self.free=set(); self.callers={}
        self.timing={}; self.blocked=set(); self.weather=None
        self.pp_disagreements=[]

    def pressure(self, recipient, move):
        data=GenData.from_gen(4).moves.get(move,{})
        eligible=data.get('target') in {'all','allAdjacent','allAdjacentFoes','any','normal','randomNormal','scripted'} or data.get('flags',{}).get('mustpressure')
        if not eligible or recipient is None: return 0
        ability=self.abilities.get(recipient)
        if ability is not None: return int(ability=='pressure')
        species=ident(self.details.get(recipient,'').split(',')[0])
        entry=GenData.from_gen(4).pokedex.get(species)
        if not entry: return None
        possible={ident(v) for v in entry.get('abilities',{}).values()}
        if 'pressure' not in possible: return 0
        return 1 if possible=={'pressure'} else None

    def pressure_recipient(self, user, logged_recipient, move):
        """Gen4 singles: protocol display target is not always a Pressure target."""
        data=GenData.from_gen(4).moves.get(move,{})
        target=data.get('target'); flags=data.get('flags',{})
        if flags.get('mustpressure') or target in {'all','allAdjacent','allAdjacentFoes'}:
            return self.active.get('p2' if user.startswith('p1') else 'p1')
        if target in {'foeSide','self','allySide','allyTeam','allies','adjacentAlly','adjacentAllyOrSelf'}:
            return None
        if logged_recipient == user:
            return None
        return logged_recipient

    def find_pp(self, who, move):
        return next((v for k,v in self.pp.get(who,{}).items() if k==move or (k.startswith('hiddenpower') and move.startswith('hiddenpower'))),None)

    def feed(self, message):
        if len(message)<2: return
        kind=message[1]
        if kind=='init' and message[2:] == ['battle']: self.beginning_seen=True
        if kind=='turn': self.turn=int(message[2]); self.callers={}
        if kind=='-weather':
            if message[2]=='none': self.weather=None
            elif '[upkeep]' not in message[3:]:
                cause=next((v.split(': ',1)[1] for v in message[3:] if v.startswith('[from] ability: ')),None)
                source=next((actor(v[5:]) for v in message[3:] if v.startswith('[of] ')),None)
                self.weather=dict(kind=ident(message[2]),start_turn=self.turn,source=source,
                                  permanent=True if cause and ident(cause)=='sandstream' else None)
            return
        if kind=='request' and len(message)>2 and message[2]:
            raw=json.loads(message[2])
            if not raw: return
            side=raw.get('side',{}); self.role=side.get('id',self.role)
            for mon in side.get('pokemon',[]):
                who=mon['ident']; self.details[who]=mon.get('details','')
                if mon.get('baseAbility'): self.abilities[who]=ident(mon['baseAbility'])
                cache=self.pp.setdefault(who,{})
                # Only an observed beginning of a standard selected-format battle.
                if not self.initialized and self.beginning_seen and self.turn<=1:
                    for move in mon.get('moves',[]):
                        data=GenData.from_gen(4).moves.get(move,GenData.from_gen(4).moves.get('hiddenpower') if move.startswith('hiddenpower') else None)
                        if data:
                            maximum=int(data['pp']*8/5)
                            cache[move]=dict(value=maximum,max_pp=maximum,source='initial_public_rule')
                if mon.get('active'):
                    self.active[self.role]=who
                    active_moves=raw.get('active',[{}])[0].get('moves',[]) if raw.get('active') else []
                    if active_moves:
                        self.free.discard(who)
                    for move in active_moves:
                        name=move['id']; prior=self.find_pp(who,name)
                        if 'pp' in move:
                            if self.beginning_seen and prior and prior['value'] is not None and prior['value']!=move['pp']:
                                self.pp_disagreements.append(dict(actor=who,move=name,predicted=prior['value'],authoritative=move['pp'],turn=self.turn))
                            key=next((k for k in cache if k==name or (k.startswith('hiddenpower') and name.startswith('hiddenpower'))),name)
                            cache[key]=dict(value=move['pp'],max_pp=move.get('maxpp',prior['max_pp'] if prior else None),source='own_request')
                        elif name!='struggle':
                            self.free.add(who)
                            if ident(name)=='outrage' and self.moves.get(who)=='outrage':
                                self.timing.setdefault(who,{}).setdefault('lockedmove',dict(start_turn=max(0,self.turn-1),confirmed=True))['confirmed']=True
            self.initialized=True
            return
        who=actor(message[2]) if len(message)>2 else None
        if who is None: return
        timing=self.timing.setdefault(who,{})
        if kind in {'switch','drag','replace'}:
            self.active[who[:2]]=who; self.details[who]=message[3]; timing.clear(); self.free.discard(who)
        elif kind=='faint':
            if self.active.get(who[:2])==who: self.active.pop(who[:2],None)
            self.free.discard(who)
        elif kind in {'-start','-singleturn'}:
            effect=ident(message[3].removeprefix('move: '))
            timing.setdefault(effect,dict(start_turn=self.turn,confirmed=True))
            if effect=='confusion': timing.pop('lockedmove',None)
        elif kind=='-end': timing.pop(ident(message[3].removeprefix('move: ')),None)
        elif kind=='-enditem' and any(v=='[from] move: Knock Off' for v in message[4:]): self.blocked.add(who)
        elif kind=='-ability': self.abilities[who]=ident(message[3])
        elif kind=='-endability': self.abilities.pop(who,None)
        elif kind=='move':
            move=ident(message[3]); prior=self.moves.get(who); self.moves[who]=move
            called=any(v=='[from] move: Sleep Talk' for v in message[4:])
            locked=any(v=='[from] lockedmove' for v in message[4:])
            if move=='outrage':
                if not locked and (prior!=move or (who[:2]==self.role and who not in self.free and not called)):
                    timing['lockedmove']=dict(start_turn=self.turn,confirmed=False)
            else: timing.pop('lockedmove',None)
            if who[:2]==self.role:
                payer=self.callers.get(who) if called else move
                if move=='sleeptalk' and not called: self.callers[who]=move
                cache=self.find_pp(who,payer) if payer else None
                if cache is not None and cache['value'] is not None and move!='struggle':
                    if not locked and (called or who not in self.free):
                        target=actor(message[4]) if len(message)>4 else None
                        if target is None: target=self.active.get('p2' if who[:2]=='p1' else 'p1')
                        extra=self.pressure(self.pressure_recipient(who,target,move),move)
                        if extra is None: cache.update(value=None,source='unresolved_public_pp_cost')
                        else:
                            cache.update(value=max(0,cache['value']-(0 if called else 1)-extra),source='public_pp_events')
        # Public ability reactions, including a weather source outside actor messages,
        # are used only for PP-cost confidence, never a private identity input.
        owner=next((actor(v[5:]) for v in message[3:] if v.startswith('[of] ')),who)
        for value in message[3:]:
            if owner and value.startswith('[from] ability: '): self.abilities[owner]=ident(value.split(': ',1)[1])

    def snapshot(self):
        return copy.deepcopy(dict(version=1,weather=self.weather,effect_timing=self.timing,own_pp=self.pp,
                                  item_acquisition_blocked=sorted(self.blocked),last_moves=self.moves,pp_disagreements=self.pp_disagreements))
