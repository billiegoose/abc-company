export type Document = Readonly<{text:string}>;
// Placeholder handle, interpreted only by the trusted environment.
export type EditCapability = Readonly<{handle:number}>;
export type EditAction = Readonly<{capability:EditCapability;args:readonly [start:number,end:number,text:string]}>;
