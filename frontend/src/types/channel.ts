interface Growth30d {
  abs: number;
  percent: number;
}

interface Channel {
  id: number;
  name: string;
  username: string;
  type: 'channel' | 'group';
  subscribers: number;
  category: string;
  verified: boolean;
  country: string;
  imageUrl: string;
  er_percent: number; 
  growth_30d: Growth30d;
  average_reach: number;
  citation_index: number;
}

interface ChannelsProps {
  channels: Channel[];
}

type MainCharactersOfChannel = Pick<Channel, 'name' | 'username' | 'subscribers' | 'er_percent' | 'growth_30d'> 

interface MainCharactersOfChannelAndColor extends MainCharactersOfChannel {
  color: string
}

interface CollectionPageProps {
  title: string;
  description: string;
  channel_count: number;
  channels: MainCharactersOfChannelAndColor[];
}

interface Kpi {
  label: string;
  value: number;
  delta?: number;
  percentDelta?: number;
  positive: boolean;
}

interface GrowthSubscribersData {
  date: string;
  подписчики: number;
}

interface MetricDef {
  key: string;
  label: string;
}

interface ComparePageProps {
  metrics: MetricDef[];
  channels: Channel[]
}

export type { Channel, 
  ChannelsProps, 
  Kpi, 
  GrowthSubscribersData, 
  MetricDef, 
  ComparePageProps,
  MainCharactersOfChannel,
  MainCharactersOfChannelAndColor,
  CollectionPageProps,
  Growth30d 
};
