/**
 * @copyright (C) 2017 Melexis N.V.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 *
 */
#include "MLX90640_I2C_Driver.h"
#include "main.h"
#include "math.h"

#define SCL_HIGH HAL_GPIO_WritePin(SWI2C_SCL_GPIO_Port,SWI2C_SCL_Pin,GPIO_PIN_SET)
#define SCL_LOW  HAL_GPIO_WritePin(SWI2C_SCL_GPIO_Port,SWI2C_SCL_Pin,GPIO_PIN_RESET)

#define SDA_HIGH HAL_GPIO_WritePin(SWI2C_SDA_GPIO_Port,SWI2C_SDA_Pin,GPIO_PIN_SET)
#define SDA_LOW  HAL_GPIO_WritePin(SWI2C_SDA_GPIO_Port,SWI2C_SDA_Pin,GPIO_PIN_RESET)

#define SDA_IN   SWI2C_SDA_GPIO_Port->CRL&=0xF0FFFFFF;SWI2C_SDA_GPIO_Port->CRL|=(4<<24)
#define SDA_OUT  SWI2C_SDA_GPIO_Port->CRL&=0xF0FFFFFF;SWI2C_SDA_GPIO_Port->CRL|=(3<<24)

#define sda      HAL_GPIO_ReadPin(SWI2C_SDA_GPIO_Port,SWI2C_SDA_Pin)
#define scl      HAL_GPIO_ReadPin(SWI2C_SCL_GPIO_Port,SWI2C_SCL_Pin)

#define SWI2C_SCL_Pin GPIO_PIN_7
#define SWI2C_SCL_GPIO_Port GPIOB
#define SWI2C_SDA_Pin GPIO_PIN_6
#define SWI2C_SDA_GPIO_Port GPIOB


int  I2CSendByte(int8_t);
void I2CReadBytes(int, char *);
void I2CStart(void);
void I2CStop(void);
void I2CRepeatedStart(void);
void I2CSendACK(void);
void I2CSendNack(void);
int  I2CReceiveAck(void);
void Wait(int);

static int freqCnt = 0;


void MLX90640_I2CInit()
{   
		GPIO_InitTypeDef GPIO_Initure;
    __HAL_RCC_GPIOB_CLK_ENABLE();  
    
  
    /*Configure GPIO pins : PB6 SCL */
    GPIO_Initure.Pin = SWI2C_SCL_Pin;
    GPIO_Initure.Mode = GPIO_MODE_OUTPUT_PP;
    GPIO_Initure.Speed = GPIO_SPEED_FREQ_HIGH;
    HAL_GPIO_Init(SWI2C_SCL_GPIO_Port, &GPIO_Initure);
  
    /*Configure GPIO pins : PB7 SDA*/ 
    GPIO_Initure.Pin = SWI2C_SDA_Pin;
    GPIO_Initure.Mode = GPIO_MODE_OUTPUT_OD;  
    GPIO_Initure.Speed = GPIO_SPEED_FREQ_HIGH;
    HAL_GPIO_Init(SWI2C_SDA_GPIO_Port, &GPIO_Initure);
  
    HAL_GPIO_WritePin(SWI2C_SDA_GPIO_Port, SWI2C_SDA_Pin, GPIO_PIN_SET); 
	  HAL_GPIO_WritePin(SWI2C_SCL_GPIO_Port, SWI2C_SCL_Pin, GPIO_PIN_SET); 
	
    I2CStop();
}
    
int MLX90640_I2CRead(uint8_t slaveAddr, uint16_t startAddress,uint16_t nMemAddressRead, uint16_t *data)
{
    uint8_t sa;
    int ack = 0;
    int cnt = 0;
    int i = 0;
    char cmd[2] = {0,0};
    char i2cData[1664] = {0};
    uint16_t *p;
    
    p = data;
    sa = (slaveAddr << 1);
    cmd[0] = startAddress >> 8;
    cmd[1] = startAddress & 0x00FF;
    
    I2CStop();
    Wait(freqCnt);  
    I2CStart();
    Wait(freqCnt);
    
    ack = I2CSendByte(sa);
    if(ack != 0)
    {
        return -1;
    } 
    
    ack = I2CSendByte(cmd[0]);   
    if(ack != 0)
    {
        return -1;
    }
    
    ack = I2CSendByte(cmd[1]);    
    if(ack != 0)
    {
        return -1;
    }  
    
    I2CRepeatedStart();
       
    sa = sa | 0x01;
    
    ack = I2CSendByte(sa);
    if(ack != 0)
    {
        return -1;
    } 
        
    I2CReadBytes((nMemAddressRead << 1), i2cData);
              
    I2CStop();   

    for(cnt=0; cnt < nMemAddressRead; cnt++)
    {
        i = cnt << 1;
        *p++ = ((int16_t)i2cData[i]<<8 )|(int16_t)i2cData[i+1];
    } 
    return 0;
  
} 

void MLX90640_I2CFreqSet(int freq)
{
    freqCnt = freq>>1;
}

int MLX90640_I2CWrite(uint8_t slaveAddr, uint16_t writeAddress, uint16_t data)
{
    uint8_t sa;
    int ack = 0;
    char cmd[4] = {0,0,0,0};
    static uint16_t dataCheck;

    sa = (slaveAddr << 1);
    cmd[0] = writeAddress >> 8;
    cmd[1] = writeAddress & 0x00FF;
    cmd[2] = data >> 8;
    cmd[3] = data & 0x00FF;

    I2CStop();
    Wait(freqCnt);
    I2CStart();
    ack = I2CSendByte(sa);
    if (ack != 0x00)
    {
        return 1; 
    }  
    
    for(int i = 0; i<4; i++)
    {
        ack = I2CSendByte(cmd[i]);
    
        if (ack != 0x00)
        {
            return -1;
        }  
    }           
    I2CStop();   
    
    MLX90640_I2CRead(slaveAddr,writeAddress,1, &dataCheck);
    
    if ( dataCheck != data)
    {
        return -2;
    }    
    
    return 0;
}

int I2CSendByte(int8_t data)
{
   int ack = 1;
   int8_t byte = data; 
   SDA_OUT;
   for(int i=0;i<8;i++)
   {
       Wait(freqCnt);
       
       if(byte & 0x80)
       {
           SDA_HIGH;
       }
       else
       {
           SDA_LOW;
       }
       Wait(freqCnt);
       SCL_HIGH;
       Wait(freqCnt);
       Wait(freqCnt);
       SCL_LOW;
       byte = byte<<1;        
   }    
   
   Wait(freqCnt);
   ack = I2CReceiveAck();
   
   return ack; 
}

void I2CReadBytes(int nBytes, char *dataP)
{
    char data;
    for(int j=0;j<nBytes;j++)
    {
        Wait(freqCnt);
        SDA_IN;    
        
        data = 0;
        for(int i=0;i<8;i++){
            Wait(freqCnt);
            SCL_HIGH;
            Wait(freqCnt);
            data = data<<1;
            if(sda == 1){
                data = data+1;  
            }
            Wait(freqCnt);
            SCL_LOW;
            Wait(freqCnt);
        }  
        
        if(j == (nBytes-1))
        {
            I2CSendNack();
        }
        else
        {                  
            I2CSendACK();
        }
            
        *(dataP+j) = data; 
    }    
    
}
        
void Wait(int freqCnt)
{
    int cnt;
//    for(int i = 0;i<freqCnt;i++)
//    {
//        cnt = cnt++; 
//    }    
	  while(freqCnt--)
    for(cnt=7;cnt>0;cnt--); 
} 

void I2CStart(void)
{
		SDA_OUT;
    SDA_HIGH;
    SCL_HIGH;
    Wait(freqCnt);
    Wait(freqCnt);
    SDA_LOW;
    Wait(freqCnt);
    SCL_LOW;
    Wait(freqCnt);    
    
}

void I2CStop(void)
{
		SDA_OUT;
    SCL_LOW;
    SDA_LOW;
    Wait(freqCnt);
    SCL_HIGH;
    Wait(freqCnt);
    SDA_HIGH;
    Wait(freqCnt);
} 
 
void I2CRepeatedStart(void)
{
		SDA_OUT;
    SCL_LOW;
    Wait(freqCnt);
    SDA_HIGH;
    Wait(freqCnt);
    SCL_HIGH;
    Wait(freqCnt);
    SDA_LOW;
    Wait(freqCnt);
    SCL_LOW;
           
}

void I2CSendACK(void)
{
		SDA_OUT;
    SDA_LOW;
    Wait(freqCnt);
    SCL_HIGH;
    Wait(freqCnt);
    Wait(freqCnt);
    SCL_LOW;
    Wait(freqCnt);
    SDA_HIGH;
    
}

void I2CSendNack(void)
{
		SDA_OUT;
    SDA_HIGH;
    Wait(freqCnt);
    SCL_HIGH;
    Wait(freqCnt);
    Wait(freqCnt);
    SCL_LOW;
    Wait(freqCnt);
    SDA_HIGH;
    
}

int I2CReceiveAck(void)
{
    int ack;
    
    SDA_IN;
    Wait(freqCnt);
    SCL_HIGH;
    Wait(freqCnt);
    if(sda == 0)
    {
        ack = 0;
    }
    else
    {
        ack = 1;
    }
    Wait(freqCnt);        
    SCL_LOW;
    SDA_LOW;
    
    return ack;    
}  


//#include "MLX90640_I2C_Driver.h"
//#include "i2c.h"   // 这里面有 hi2c2

////------------------------------------------------------------
//// 初始化I2C
////------------------------------------------------------------
//void MLX90640_I2CInit(void)
//{
//    // 使用 CubeMX 已经生成的 MX_I2C2_Init()
//    MX_I2C2_Init();
//}

////------------------------------------------------------------
//// 设置I2C速度（这里我们简单提供接口，但实际频率已在 MX_I2C2_Init 里配置）
//// freq 单位: kHz，比如 100 -> 100kHz
////------------------------------------------------------------
//void MLX90640_I2CFreqSet(int freq)
//{
//    // 如果要动态修改速度，可以这样：
//    // hi2c2.Init.ClockSpeed = freq*1000;
//    // HAL_I2C_Init(&hi2c2);
//    (void)freq; // 默认用100kHz, 不做事也行
//}

////------------------------------------------------------------
//// 一次性长读: 读 nMemAddressRead 个 16bit word
////------------------------------------------------------------
//int MLX90640_I2CRead(uint8_t slaveAddr, uint16_t startAddress,
//                     uint16_t nMemAddressRead, uint16_t *data)
//{
//    HAL_StatusTypeDef res;
//    int length = nMemAddressRead * 2;
//    uint8_t rxbuf[1668];   // 最大长度 (834 words*2)

//    if(length > sizeof(rxbuf)) return -99; //安全保护

//    res = HAL_I2C_Mem_Read(&hi2c2,
//                           (slaveAddr << 1),
//                           startAddress,
//                           I2C_MEMADD_SIZE_16BIT,
//                           rxbuf,
//                           length,
//                           200);
//    if(res != HAL_OK) return -1;

//    for(int i=0; i<nMemAddressRead; i++)
//    {
//        data[i] = ((uint16_t)rxbuf[2*i] << 8) | rxbuf[2*i + 1];
//    }

//    return 0;
//}

////------------------------------------------------------------
//// 一次性写: 向寄存器写1个16bit word, 并读回校验
////------------------------------------------------------------
//int MLX90640_I2CWrite(uint8_t slaveAddr, uint16_t writeAddress, uint16_t data)
//{
//    HAL_StatusTypeDef res;
//    uint8_t buf[2];
//    uint8_t checkBuf[2];
//    uint16_t verify;

//    buf[0] = (uint8_t)(data >> 8);   // 高字节先传
//    buf[1] = (uint8_t)(data & 0xFF);

//    // 写一个16bit寄存器
//    res = HAL_I2C_Mem_Write(&hi2c2,
//                            (slaveAddr << 1),
//                            writeAddress,
//                            I2C_MEMADD_SIZE_16BIT,
//                            buf, 2, 100);
//    if(res != HAL_OK) return -1;

//    // 读回来确认
//    res = HAL_I2C_Mem_Read(&hi2c2,
//                           (slaveAddr << 1),
//                           writeAddress,
//                           I2C_MEMADD_SIZE_16BIT,
//                           checkBuf, 2, 100);
//    if(res != HAL_OK) return -2;

//    verify = ((uint16_t)checkBuf[0] << 8) | checkBuf[1];
//    if(verify != data) return -3;

//    return 0;
//}



