/* Versioned, derived quarter-circle tables shared by scene save and export. */
import {circleInsets,normalizeRect} from './engine.js';

const MAX_PROFILE_RADIUS=2047;

export function withPrecomputedCurves(scene){
  const {precomputedCurves:previous,...snapshot}=scene;
  const radii=new Set();
  for(const shape of snapshot.shapes){
    for(const radius of normalizeRect(shape).radii){
      if(radius>0&&radius<=MAX_PROFILE_RADIUS)radii.add(radius);
    }
  }
  if(!radii.size)return snapshot;
  snapshot.precomputedCurves={
    version:1,
    profiles:[...radii].sort((a,b)=>a-b).map(radius=>({radius,insets:[...circleInsets(radius)]}))
  };
  return snapshot;
}

export function validatePrecomputedCurves(section){
  if(section===undefined)return;
  if(section?.version!==1||!Array.isArray(section.profiles))throw Error('Invalid precomputed curve section');
  let previous=0;
  for(const profile of section.profiles){
    const {radius,insets}=profile??{};
    if(!Number.isInteger(radius)||radius<=previous||radius>MAX_PROFILE_RADIUS||
       !Array.isArray(insets)||insets.length!==radius||
       !insets.every((value,index)=>Number.isInteger(value)&&value>=0&&value<=(index?insets[index-1]:radius))){
      throw Error('Invalid precomputed curve profile');
    }
    previous=radius;
  }
}
