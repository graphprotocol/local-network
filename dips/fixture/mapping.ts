import { ethereum } from "@graphprotocol/graph-ts";
import { Tick } from "./generated/schema";
export function handleBlock(block: ethereum.Block): void {
  let tick = new Tick("latest");
  tick.block = block.number;
  tick.save();
}
