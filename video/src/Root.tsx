import React from "react";
import { Composition } from "remotion";
import { ALG0Video, TOTAL } from "./Video";

export const RemotionRoot: React.FC = () => (
  <Composition id="ALG0" component={ALG0Video} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />
);
